# Product Simplification Plan

This is the near-term direction after the current AI pipeline work. The app should become simpler: normal social posting plus ranked vibe-check matches.

## Core Product

Users should have two main actions:

1. Post normally.
2. Enter a ranked vibe-check match for the weekly vibe.

Normal posts:

- User uploads an outfit video.
- Other users can like, rate, and comment.
- Likes and comments still need to be added/finished.

Ranked vibe-check:

- There is one weekly vibe.
- User records/uploads a fit-check video for that vibe.
- AI review can run on the video.
- The user enters ranked matchmaking.
- When another user near their rank submits a ranked fit-check, the two posts are matched.
- Both users receive a push notification.
- The pair appears side-by-side in the feed.
- Other users rate the matchup.
- Match result updates rank.

## League Direction

Remove or de-emphasize custom/private leagues for now.

The league system should become ranked matchmaking:

```text
ranked entry
  -> submit post for active vibe
  -> wait for nearby-rank opponent
  -> create matchup
  -> notify both users
  -> show side-by-side in feed
  -> collect ratings
  -> resolve and update rank
```

This avoids too many product modes and makes the app easier to understand.

## AI Direction

For vibe-check scoring, VLM can be used directly for now. We do not need to block on another model training cycle before testing the product loop.

Current useful AI pieces:

- Video review endpoint.
- 3-frame extraction.
- FASHN Gaussian-noise preprocessing for the visual classifier.
- VLM one-shot scoring against a free-form vibe.
- FashionSigLIP classifier as a separate style signal.

Keep the classifier result visible in testing, but product UX can prioritize the VLM review because it gives an understandable score and reason.

## Wardrobe AI Gap

Wardrobe remains unresolved.

Open questions:

- Should wardrobe recommendations be VLM-first, item-based embedding-first, or hybrid?
- Do we need item segmentation/crops before wardrobe matching?
- Should user wardrobe images be clean product-like item photos, full outfits, or both?
- Can we use the FASHN item-region pipeline to bootstrap item-level embeddings?

Next practical step:

- Continue generating item-region masks with `pipeline.segmentation.prepare_fashn_item_regions_dataset`.
- Use the resulting region metadata/crops for experiments, not product UX yet.
- Define one small wardrobe task first, such as “pick one item from my wardrobe that best fits this weekly vibe.”

## Remaining Work

- Clean the upload / AI review UI. Current screen is test-oriented and has awkward states.
- Persist AI review results on posts.
- Add comments.
- Add likes.
- Simplify or replace league screens with ranked matchmaking screens.
- Add push notifications for match found and match resolved.
- Add matchmaking logic by nearby rank.
- Add side-by-side matchup feed for ranked vibe-check posts.
- Decide wardrobe AI strategy.
- Finish item-based masking and evaluate if it is useful for wardrobe.
