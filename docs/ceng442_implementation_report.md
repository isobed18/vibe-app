# CENG-442 Microservice Architecture
## Submission 2 — Implementation Report
**Project Name:** Vibe: Social Fashion Leagues  
**Academic Term:** Spring 2026  
**Team Members:**  
*   Ishak Bedir Yorganci - 23118080033  
*   Yusuf Duman - 22118080056  

---

## 1. Introduction

**Vibe** is a mobile-first, microservice-based social fashion platform designed to combine short-form outfit posting, gamified league battles, and AI-supported wardrobe intelligence. The platform provides an engaging, gamified ecosystem where users upload outfit showcase videos, compete in weekly-themed fashion leagues, rate other users' outfits, manage their personal digital wardrobes, and receive AI-driven style and compatibility suggestions.

From a systems engineering perspective, Vibe's backend is decomposed into four domain-specific business microservices behind an API Gateway, adhering to the database-per-service pattern. Because video streaming and deep learning inference represent distinct resource requirements, the architecture separates lightweight transaction processing (microservices running inside Docker containers) from heavy GPU-accelerated workloads (Outfit Transformer, FashionCLIP, Gemma VLM) running via a local Host ML Helper service. This report details the final implementation, architectural decisions, inter-service patterns, solved technical challenges, and verification results of the system.

---

## 2. Final System Architecture

The implemented system consists of a public Nginx API Gateway routing requests to four containerized microservices. Supporting infrastructure includes Redis (for caching AI recommendation results), MinIO (S3-compatible storage for wardrobe media assets), and a dedicated Host ML Helper running on the host machine to access the local GPU for AI models.

```mermaid
graph TD
    Client[React Native / Expo App] -->|Port 8000| Gateway[Nginx API Gateway]
    
    subgraph "Business Services (Docker Network)"
        Gateway -->|/auth, /users, /follows| UserSvc[User Service :8001]
        Gateway -->|/posts, /feed, /comments, /ratings| ContentSvc[Content Service :8002]
        Gateway -->|/leagues, /battles| LeagueSvc[League Service :8003]
        Gateway -->|/ai| AISvc[AI Service :8004]
    end

    subgraph "Infrastructure & Data Layers"
        UserSvc -->|SQLite WAL| UserDB[(user.db)]
        ContentSvc -->|SQLite WAL| ContentDB[(content.db)]
        LeagueSvc -->|SQLite WAL| LeagueDB[(league.db)]
        AISvc -->|SQLite WAL| AIDB[(ai.db)]
        
        AISvc -->|Cache-Aside| Redis[(Redis Cache)]
        UserSvc -->|Storage| MinIO[(MinIO Object Storage)]
        ContentSvc -->|Storage| MinIO
    end

    subgraph "Host AI Execution (Local GPU)"
        AISvc -->|HTTP REST| MLHelper[Host ML Helper :8010]
        MLHelper -->|Model Inference| OT[Outfit Transformer]
        MLHelper -->|Zero-Shot Classify| FCLIP[FashionCLIP]
        MLHelper -->|Metadata Naming| Gemma[Gemma 4:12B VLM]
    end
```

### 2.1 API Gateway Configuration & Routing
Nginx acts as the single entry point. The following critical configurations are implemented in the API gateway (`nginx.conf`):

*   **Dynamic Service Discovery:** To avoid static upstream configurations that fail when containers scale or restart, Nginx is integrated with Docker's embedded DNS server (`127.0.0.11`) with a short cache lifetime (`valid=5s`):
    ```nginx
    resolver 127.0.0.11 valid=5s ipv6=off;
    ```
    Endpoints route requests dynamically using variable backends. For example:
    ```nginx
    location ~ ^/(swipe|ai|recommend) {
        set $ai_backend ai-service:8004;
        proxy_pass http://$ai_backend;
    }
    ```
*   **Internal Path Protection:** Internal inter-service communication routes are blocked at the gateway level to prevent external clients from calling unauthenticated internal APIs (e.g., awarding XP/RP, manual notification triggers):
    ```nginx
    location ~ (/internal/|/callback$) {
        default_type application/json;
        return 403 '{"detail":"Forbidden: internal endpoint"}';
    }
    ```
*   **IP-Based Rate Limiting Bypass:** To prevent automated testing scripts and CI runners (like GitHub Actions) from encountering `429 Too Many Requests` during rapid test cycles, Nginx dynamically exempts private/internal IP ranges using `geo` and `map` blocks:
    ```nginx
    geo $rl_exempt {
        default          0;
        127.0.0.1        1;
        10.0.0.0/8       1;
        172.16.0.0/12    1;   # Docker bridge subnet (contains GitHub Actions runners)
        192.168.0.0/16   1;
    }
    map $rl_exempt $rl_key {
        0  $binary_remote_addr;
        1  "";
    }
    limit_req_zone $rl_key zone=api_limit:10m rate=120r/m;
    ```
    If `$rl_key` resolves to an empty string, Nginx bypasses the limit calculation entirely. For non-exempt external clients, strict limits are enforced across four distinct zones: `auth_limit` (10 r/m), `api_limit` (120 r/m), `upload_limit` (20 r/m), and `swipe_limit` (60 r/m).

### 2.2 Database Concurrency Pattern (SQLite WAL Mode)
To adhere to the database-per-service pattern while keeping the project lightweight for local development and demonstration, each microservice owns an isolated SQLite database file. To overcome SQLite's default writer lock-out issues under concurrent web workloads, Write-Ahead Logging (WAL) is verifiably configured on database setup via SQLAlchemy connection hooks:
```python
@event.listens_for(engine, "connect")
def _set_wal(dbapi_conn, _):
    dbapi_conn.execute("PRAGMA journal_mode=WAL")
    dbapi_conn.execute("PRAGMA synchronous=NORMAL")
    dbapi_conn.execute("PRAGMA foreign_keys=ON")
```
*   `journal_mode=WAL` permits concurrent readers and writers to operate without mutual blocks, greatly improving system throughput.
*   `synchronous=NORMAL` reduces disk synchronization calls, accelerating database transactions significantly while retaining stability.

### 2.3 Shared-Secret JWT Verification
Rather than introducing a central authentication service lookup bottleneck on every single API request, all microservices share a cryptographic secret. When a client performs a request with a Bearer JWT, the gateway passes the header through, and each microservice verifies the token's validity locally using standard JWT libraries. This decentralizes authentication and preserves service isolation.

### 2.4 Original vs. Processed Media Split
The media storage architecture uses MinIO. Initially, uploading a wardrobe item directly overwrote the original file with a segmented cutout garment image generated by the AI model. To improve the user experience, the system implements a split-media model:
1.  **Original Media (`image_url`):** The user's original uploaded photo is stored and displayed on user-facing UI cards to maintain grid aesthetic quality.
2.  **Processed Media (`processed_s3_object_key`):** The segmented cutout (where background pixels are transparent or filtered out) is stored separately and used exclusively as the input to the visual embedding model.

---

## 3. Microservice Descriptions

The system splits domains across five services. The details of their schemas, APIs, and business logic are summarized below:

| Microservice | Port | Owned Data Tables / Files | Key APIs Exposed | Boundary Rationale |
| :--- | :--- | :--- | :--- | :--- |
| **API Gateway** | 8000 | Nginx RAM / Cache | `/health`, upstream proxying | Dynamic routing, SSL termination, and rate-limiting. |
| **User Service** | 8001 | `users`, `user_follows`, `notifications` | `/auth`, `/users`, `/follows`, `/notifications`, `/ws/notifications` | Manages user identity, social relationships, gamification progress, and WebSocket notifications. |
| **Content Service** | 8002 | `posts`, `ratings`, `vibes` | `/vibes`, `/posts`, `/feed`, `/comments`, `/ratings` | Manages video combinations, community rating loops, and weekly theme configurations. |
| **League Service** | 8003 | `seasons`, `leagues`, `league_members`, `matchups`, `ranked_queue` | `/seasons`, `/leagues`, `/battles`, `/ws/leagues` | Handles matchmaking, tournament seasons, ELO rank changes, and live league leaderboards. |
| **AI Service** | 8004 | `swipe_items`, `swipe_actions` | `/swipe`, `/ai/style-profile`, `/ai/wardrobe` | Processes swipe stats, outfit compatibility, slot-completions, and calls the Host ML Helper. |

---

### 3.1 User Service
The User Service handles user identity, follows, push tokens, and notification dispatch.

```mermaid
erDiagram
    USERS {
        string id PK
        string username
        string email
        string password_hash
        string avatar_url
        string bio
        string gender
        int total_points
        boolean is_admin
        int xp
        int level
        string rank_tier
        int rank_points
        int followers_count
        int following_count
        string push_token
        int current_streak
        int longest_streak
        date last_active_date
        int post_streak
        int longest_post_streak
        date last_post_date
        int battle_streak
        int longest_battle_streak
        date last_battle_date
        int posts_count
        int battle_wins
        int weekly_battle_wins
    }
    USER_FOLLOWS {
        string id PK
        string follower_id FK
        string following_id FK
        datetime created_at
    }
    NOTIFICATIONS {
        string id PK
        string user_id FK
        string type
        string title
        string body
        string related_id
        boolean is_read
        datetime created_at
    }
    USERS ||--o{ USER_FOLLOWS : "follower / following relationship"
    USERS ||--o{ NOTIFICATIONS : "receives"
```

#### WebSocket Notification Altyapısı (`websocket.py`)
To send real-time alerts to the React Native app, the service implements a Starlette-based WebSocket manager at `WS /ws/notifications?token=<JWT>`. 
Because database transactions and API updates run on synchronous worker threads (which block Uvicorn's async event loop), pushing a message to an active WebSocket connection safely requires thread-safe dispatching:
```python
def push_notification_threadsafe(user_id: str, payload: dict) -> None:
    loop = _main_loop  # ASGI event loop captured at startup
    if loop is None or not manager.is_connected(user_id):
        return
    message = {"type": "notification", "data": payload}
    asyncio.run_coroutine_threadsafe(manager.push(user_id, message), loop)
```
This configuration bypasses cross-thread collision issues and pushes messages immediately to clients.

#### Expo Push Notification Integration
For background alerts, the service integrates with the Expo Push API (`https://exp.host/--/api/v2/push/send`). If a target user has a registered `push_token` (e.g., `ExponentPushToken[...]`), the service initiates a background HTTP request to Expo's push gateway. This logic is decoupled with try-except blocks so that network delays or failed tokens do not cause transaction rollbacks in main API requests.

---

### 3.2 Content Service
The Content Service aggregates user posts, comments, ratings, and weekly "Vibe" themes.

```mermaid
erDiagram
    POSTS {
        string id PK
        string user_id "Reference String"
        string vibe_id FK
        string league_id "Reference String"
        string video_url
        string caption
        float avg_rating
        int rating_count
        string visibility
        datetime created_at
    }
    RATINGS {
        string id PK
        string user_id "Reference String"
        string post_id FK
        int score
        datetime created_at
    }
    VIBES {
        string id PK
        string title
        string description
        boolean is_active
        datetime created_at
    }
    POSTS ||--o{ RATINGS : "receives rating"
    VIBES ||--o{ POSTS : "categorizes post"
```

#### Rating Aggregation Logic
To optimize feed display times, average ratings are denormalized. When a user rates a post (1 to 5 stars) via `/ratings`, the database:
1.  Inserts or updates the user's rating in `ratings`.
2.  Computes the updated average score and rating count using a SQL aggregation query:
    ```sql
    SELECT AVG(score), COUNT(id) FROM ratings WHERE post_id = :post_id
    ```
3.  Writes the results directly to the `avg_rating` and `rating_count` columns of the target post in `posts`. This avoids expensive SQL joins during feed retrieval.

#### Dynamic Discovery Feed Engine
The public feed (`GET /posts/feed?following=false`) uses a discovery ranking algorithm. Rather than returning chronological posts, each post is scored according to:
$$Score = \text{Recency} \times 0.30 + \text{Rating} \times 0.20 + \text{Engagement} \times 0.10 + \text{Jitter} \times 0.40$$
The **Jitter** term is deterministic and calculated per request to allow pagination while enabling list reshuffling on pull-to-refresh:
$$\text{Jitter} = \text{SHA256}(\text{user\_id} : \text{shuffle\_seed} : \text{post\_id})$$
To prevent a single active user from monopolizing the feed, scored posts undergo a **Round-Robin Author Distribution** pass. Posts are grouped into per-author buckets, and the final feed is generated by taking one post from each author queue in turn.

---

### 3.3 League Service
The League Service oversees seasonal cycles, competitive leagues, matchmaking, and ELO calculations.

```mermaid
erDiagram
    SEASONS {
        string id PK
        string name
        datetime start_date
        datetime end_date
        boolean is_active
    }
    LEAGUES {
        string id PK
        string name
        string description
        string creator_id "Reference String"
        string league_type
        string rank_tier
        boolean is_rank_league
        string season_id FK
    }
    LEAGUE_MEMBERS {
        string id PK
        string league_id FK
        string user_id "Reference String"
        int points
        int rank
        int wins
        int losses
    }
    MATCHUPS {
        string id PK
        string league_id FK
        string vibe_id "Reference String"
        string challenger_id "Reference String"
        string challenger_post_id "Reference String"
        string opponent_id "Reference String"
        string opponent_post_id "Reference String"
        string winner_id "Reference String"
        string status
        datetime created_at
        datetime resolved_at
    }
    RANKED_QUEUE {
        string id PK
        string user_id "Reference String"
        string vibe_id "Reference String"
        string post_id "Reference String"
        string status
        datetime joined_at
    }
    SEASONS ||--o{ LEAGUES : "contains"
    LEAGUES ||--o{ LEAGUE_MEMBERS : "tracks users"
    LEAGUES ||--o{ MATCHUPS : "contains matches"
```

#### ELO Rank Resolution Algoritması (`core/points.py`)
Matches are resolved mathematically based on ELO ratings and community rating stars:
1.  **Expected Score:** For two players $A$ and $B$, their expected scores are calculated based on their current Rank Points ($RP$):
    $$E_A = \frac{1}{1 + 10^{\frac{RP_B - RP_A}{400}}}$$
    $$E_B = \frac{1}{1 + 10^{\frac{RP_A - RP_B}{400}}}$$
2.  **Actual Score Weight:** The match outcome (win/loss) is weighted using the average rating score ($S_W \in [1, 5]$) of the winning post:
    $$A_{\text{Winner}} = \frac{S_W}{5.0}$$
    $$A_{\text{Loser}} = 1.0 - \frac{S_W}{5.0}$$
3.  **RP Delta Calculation:** The resulting points modification is:
    $$\Delta RP_{\text{Winner}} = \text{round}(K \times (A_{\text{Winner}} - E_{\text{Winner}}))$$
    $$\Delta RP_{\text{Loser}} = \text{round}(K \times (A_{\text{Loser}} - E_{\text{Loser}}))$$
    *   *Caps and Floors:* The win reward is bounded between $[+4, +50]$ RP, and the loss penalty is bounded between $[-3, -45]$ RP.
    *   *Multipliers:* Matches under the weekly themed league apply a $1.5\times$ RP multiplier. Freestyle battles apply a $0.5\times$ multiplier to prevent rank inflation.

#### Background Matchup Queue Expiration
The service starts an asynchronous loop in its lifespan manager that polls the ranked queue every 5 minutes (`300s`) and expires pending requests that have been waiting unmatched for longer than 30 minutes.

#### Circular Health Check Prevention
To prevent circular dependency crashes (where Service A checks Service B's health, and Service B checks Service A's health, leading to a startup block), League Service calls the Swagger UI `/docs` endpoints of user and content services instead of their `/health` endpoints. This ensures that the services are responsive without engaging in circular lockups.

---

### 3.4 AI Service
The AI Service interfaces with the Host ML Helper to provide wardrobe analysis, style profiles, and compatibility ranking.

```mermaid
erDiagram
    SWIPE_ITEMS {
        string id PK
        string name
        string image_url
        string category
        string brand
        string style_tags "JSON String"
        datetime created_at
    }
    SWIPE_ACTIONS {
        string id PK
        string user_id "Reference String"
        string item_id FK
        string action
        datetime created_at
    }
    SWIPE_ITEMS ||--o{ SWIPE_ACTIONS : "tracks user actions"
```

#### Outfit Transformer CP & CIR Logic
Visual compatibility suggestions are calculated by the local GPU using Sarkar et al.'s model checkpoints:
*   **Complementary Item Retrieval (CIR):** Calculates the cosine similarity between the query item embedding ($u$) and catalog candidate embeddings ($v$):
    $$\text{Similarity}(u, v) = \frac{u \cdot v}{\|u\| \|v\|}$$
*   **Taxonomy Filtering:** Before performing similarity searches, the service filters candidate items according to gender and current category exclusions (e.g., if the user is building an outfit and already selected a top, other tops are excluded from the search space).
*   **Matrix Multiplication Engine:** Because the local demo catalog contains 1,806 male and 5,000 female clothing items, in-memory matrix multiplication (`numpy.dot`) is used to return recommendations in milliseconds without requiring a dedicated vector database.

#### FashionCLIP Category Classification
To prevent Gemma VLM classification errors on photo-only uploads, the system uses a local FashionCLIP visual classifier. 
1.  The image is analyzed by FashionCLIP to produce text similarity scores against target categories (`top`, `bottom`, `feet`, `jacket`).
2.  If the top category exceeds a confidence margin of `0.05`, it is locked in.
3.  The locked category is then passed to Gemma VLM as a system prompt constraint, ensuring matching metadata.

#### Redis Caching (Cache-Aside Pattern)
AI evaluations are cached in Redis. The cache key is computed as `vibe:ai:rec:<hash>` where `<hash>` is the SHA-256 string representing the combination of the user's ID, item IDs, and slot query parameters. Cached values expire after 10 minutes (`600s`). If Redis is unavailable, the service logs the error and queries the ML helper directly.

#### Resilience Circuit Breaker (`core/http_client.py`)
To prevent Uvicorn worker thread starvation if the host GPU helper fails, all calls to the ML helper are routed through a circuit breaker:
*   If 5 consecutive HTTP calls fail, the circuit enters the **OPEN** state for 15 seconds.
*   In the **OPEN** state, all calls fail fast, raising a `CircuitOpenError` immediately.
*   After 15 seconds, the circuit enters a **HALF-OPEN** state. It passes a single test request through. If it succeeds, the circuit returns to the **CLOSED** state; otherwise, the timer resets.

---

## 4. Inter-Service Communication

External clients are restricted to public routes routed by Nginx. Services communicate internally over the Docker bridge network.

```mermaid
sequenceDiagram
    autonumber
    actor User as Mobile Client
    participant GW as Nginx Gateway
    participant CS as Content Service
    participant US as User Service
    participant LS as League Service

    User->>GW: POST /posts (Upload Video)
    GW->>CS: Route Upload Request
    Note over CS: Save MP4 video & thumbnail
    CS->>US: POST /internal/users/{id}/register-post (Streak progress)
    US-->>CS: Return streak rewards/XP metadata
    
    opt If is_ranked is True
        CS->>US: POST /internal/users/{id}/register-battle (Streak progress)
        US-->>CS: Return battle streak metadata
        CS->>LS: POST /internal/ranked/enter (Queue Entry)
        Note over LS: Check queue for opponent
        LS-->>CS: Return match result (queued or matched)
    end
    
    CS-->>User: 201 Created (Post + Rewards)
```

### 4.1 Internal API Reference
*   `GET /internal/users?ids=...` (User Service): Batched lookup to hydrate usernames and avatars for posts in a single request.
*   `GET /internal/users/{id}/following-ids` (User Service): Retrieves follower arrays to filter the user's "Takip Edilenler" feed.
*   `POST /internal/users/{id}/award` (User Service): Awards XP and RP to users when league matches are resolved.
*   `POST /internal/users/{id}/notify` (User Service): Standardized path for content/league services to trigger system and push alerts.

---

## 5. Technical Challenges and Solutions

### Challenge 1: Video Feed Half-Page Alignment Bug
*   **Problem:** On iOS and Android devices with physical screen notches or software bars, displaying fullscreen video posts caused layouts to offset. This caused the reels-style scrolling page to slide out of alignment, breaking video playback events.
*   **Solution:** The viewport height is calculated dynamically at runtime by subtracting header, tab, and banner heights. This result is applied to the FlatList's `snapToInterval`, post heights, and `getItemLayout` offsets, forcing scroll snaps to align with post cards:
    ```typescript
    const VIEWPORT_HEIGHT = Dimensions.get('window').height - HEADER_HEIGHT - TAB_BAR_HEIGHT;
    ```

### Challenge 2: Dominant Color Extraction Background Noise
*   **Problem:** Using standard K-Means color quantization on segmented wardrobe items resulted in black or transparent border pixels being categorized as the garment's dominant color.
*   **Solution:** A preprocessing step filters out pure black (`[0,0,0]`) or transparent (`alpha = 0`) pixels, as well as pixels within a 5-pixel margin of the border, before passing the array to the K-Means color quantizer:
    ```python
    # Filter background canvas and borders
    non_bg_pixels = pixels[(pixels[:, 3] > 0) & (pixels[:, :3].any(axis=1))]
    ```

### Challenge 3: VLM Metadata Hallucination and Category Errors
*   **Problem:** When uploading photo-only wardrobe items, passing cropped images directly to the Gemma VLM model caused category misclassifications (e.g., labeling a sneaker crop as a "skirt" or "top").
*   **Solution:** A two-stage pipeline is implemented. The visual helper runs a zero-shot classification using FashionCLIP first. If the category score is confident, the category is locked (e.g., `feet`) and sent to Gemma VLM as a system prompt constraint, ensuring matching metadata.

### Challenge 4: Feed Repetitiveness and Author Domination
*   **Problem:** High-frequency uploaders dominated chronological feeds, resulting in consecutive cards from the same user.
*   **Solution:** Implemented author-bucket grouping combined with a round-robin dequeuing process. The query incorporates a user-specific seed hash value, ensuring variety while preserving pagination capabilities.

### Challenge 5: Nginx Route Priority Matching Bug
*   **Problem:** Nginx checks regex matching blocks (`location ~`) in sequential order. A general `/posts|feed` block was declared above `/feed/battles`, routing league battle requests to the Content Service and throwing `404 Not Found` errors.
*   **Solution:** Reordered the configuration blocks to place the more specific league battle route above the general content routing patterns:
    ```nginx
    location ~ ^/feed/battles { ... } # League service routing
    location ~ ^/(posts|feed) { ... }  # Content service routing
    ```

### Challenge 6: Nginx `add_header` Override Behavior
*   **Problem:** Using `add_header` inside a nested location block overrides and discards all parent server-level security headers, exposing public endpoints to security vulnerabilities.
*   **Solution:** Standardized on Nginx's `default_type` configuration inside inline return location blocks (like `/health`) rather than overriding headers manually:
    ```nginx
    location = /health {
        default_type application/json;
        return 200 '{"status":"ok"}';
    }
    ```

### Challenge 7: Thread-Safe WebSocket Notifications
*   **Problem:** Pushing real-time notifications to the async WebSocket loop from synchronous SQLAlchemy database contexts triggered event loop blockages and runtime crashes.
*   **Solution:** Used `asyncio.run_coroutine_threadsafe` to schedule connection manager writes onto the primary loop from synchronous service threads:
    ```python
    asyncio.run_coroutine_threadsafe(manager.push(user_id, message), loop)
    ```

### Challenge 8: Circular Health Checks
*   **Problem:** Services executing health checks against each other's `/health` endpoints created circular dependencies, preventing services from initializing.
*   **Solution:** Replaced health check dependencies with requests to the Swagger UI `/docs` endpoints. This confirms service availability without executing internal database or service-to-service checks.

---

## 6. Verification and Test Results

The platform is covered by an automated integration and regression test suite run via PyTest inside the Docker network environment.

```bash
# Command to execute tests locally
docker compose up -d --build
pytest tests/ -v --tb=short
```

### 6.1 Test Suites Catalog
*   `test_auth_flow.py`: Verifies JWT authentication token validity, duplicate account registration blocks, and profile modification endpoints.
*   `test_battle_flow.py`: Verifies league creations, matchmaking queue entry, voting submissions, ELO point updates, and season close-outs.
*   `test_gateway_routes.py`: Verifies gateway proxy rules, internal route access restrictions (returning 403), and rate limit bypass rules.
*   `test_production.py`: Verifies the presence of security headers (X-Frame-Options, nosniff), database WAL configurations, and username feed hydration.
*   `test_post_streak.py`: Verifies user active streaks increment when posts are shared daily.
*   `test_wardrobe_ranking.py`: Verifies Outfit Transformer score calculations, slot suggestion filters, and Jaccard similarity metrics.

### 6.2 Test Coverage Summary
*   **Ruff Lints:** 0 errors (enforcing E, F, W rules; E501 ignored).
*   **Core Regression Tests:** 84 tests successfully passed.
*   **Integration Tests:** 116 tests successfully passed.

---

## 7. Conclusion and Future Work

The Vibe backend system is fully implemented and tested. By separating transaction processing from heavier machine learning workloads, the microservice architecture remains responsive and stable.

Future enhancements include:
1.  **PostgreSQL Migration:** Migrating from SQLite to PostgreSQL to handle concurrent transactions at scale.
2.  **Event-Driven Communication:** Replacing synchronous inter-service HTTP calls with an asynchronous message broker (e.g., RabbitMQ or Kafka) for events like `post.created` and `matchup.resolved`.
3.  **CDN Integration:** Placing MinIO storage buckets behind a Content Delivery Network (CDN) to optimize static video streaming performance.
4.  **Triton Inference Containerization:** Containerizing the Host ML Helper to run inside a Triton Inference Server cluster, enabling load-balanced GPU scaling.
