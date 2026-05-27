import React, { useCallback, useEffect, useState } from "react";
import {
  View,
  Text,
  StyleSheet,
  Dimensions,
  ActivityIndicator,
  TouchableOpacity,
  Image,
} from "react-native";
import {
  GestureHandlerRootView,
  GestureDetector,
  Gesture,
} from "react-native-gesture-handler";
import Animated, {
  type SharedValue,
  useAnimatedStyle,
  useSharedValue,
  withSpring,
  withTiming,
  interpolate,
  runOnJS,
} from "react-native-reanimated";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect } from "expo-router";
import { COLORS } from "../../src/constants/config";
import { swipeApi } from "../../src/services/api";

const { width: SCREEN_WIDTH, height: SCREEN_HEIGHT } = Dimensions.get("window");
const SWIPE_THRESHOLD = SCREEN_WIDTH * 0.25;
const VERTICAL_THRESHOLD = SCREEN_HEIGHT * 0.12;

type SwipeItemType = {
  id: string;
  name: string;
  image_url: string;
  category: string | null;
  brand: string | null;
  style_tags: string[] | null;
  colors: string[] | null;
  price: number | null;
};

// ── Overlay Labels ────────────────────────────────────────────────────
function OverlayLabel({
  text,
  color,
  icon,
  opacity,
}: {
  text: string;
  color: string;
  icon: string;
  opacity: SharedValue<number>;
}) {
  const style = useAnimatedStyle(() => ({
    opacity: opacity.value,
  }));

  return (
    <Animated.View style={[ol.container, { borderColor: color }, style]}>
      <Ionicons name={icon as any} size={28} color={color} />
      <Text style={[ol.text, { color }]}>{text}</Text>
    </Animated.View>
  );
}

const ol = StyleSheet.create({
  container: {
    position: "absolute",
    top: 60,
    zIndex: 10,
    paddingHorizontal: 16,
    paddingVertical: 8,
    borderRadius: 12,
    borderWidth: 3,
    backgroundColor: "rgba(0,0,0,0.6)",
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  text: { fontSize: 22, fontWeight: "900", letterSpacing: 2 },
});

// ── Main Component ────────────────────────────────────────────────────
export default function StyleSwipeScreen() {
  const [items, setItems] = useState<SwipeItemType[]>([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [loading, setLoading] = useState(true);
  const [remaining, setRemaining] = useState(0);
  const [stats, setStats] = useState({ likes: 0, superlikes: 0, total: 0 });

  const translateX = useSharedValue(0);
  const translateY = useSharedValue(0);
  const likeOpacity = useSharedValue(0);
  const nopeOpacity = useSharedValue(0);
  const superOpacity = useSharedValue(0);
  const saveOpacity = useSharedValue(0);

  const fetchItems = async (reset = false) => {
    try {
      setLoading(true);
      const { data } = await swipeApi.feed(30);
      if (reset) {
        setItems(data.items);
        setCurrentIndex(0);
      } else {
        setItems((prev) => {
          const newIds = new Set(prev.map((i) => i.id));
          const fresh = data.items.filter((i: SwipeItemType) => !newIds.has(i.id));
          return [...prev, ...fresh];
        });
      }
      setRemaining(data.remaining);
    } catch (e) {
      console.error("Swipe feed error:", e);
    } finally {
      setLoading(false);
    }
  };

  const fetchStats = async () => {
    try {
      const { data } = await swipeApi.stats();
      setStats({ likes: data.likes, superlikes: data.superlikes, total: data.total_swipes });
    } catch {}
  };

  useFocusEffect(
    useCallback(() => {
      fetchItems(true);
      fetchStats();
    }, [])
  );

  const onSwipeComplete = async (direction: "left" | "right" | "up" | "down") => {
    const item = items[currentIndex];
    if (!item) return;

    const actionMap: Record<string, string> = {
      left: "dislike",
      right: "like",
      up: "superlike",
      down: "save",
    };

    try {
      await swipeApi.swipe(item.id, actionMap[direction]);
      setStats((prev) => ({
        ...prev,
        total: prev.total + 1,
        likes: direction === "right" ? prev.likes + 1 : prev.likes,
        superlikes: direction === "up" ? prev.superlikes + 1 : prev.superlikes,
      }));
    } catch (e) {
      console.error("Swipe action error:", e);
    }

    setCurrentIndex((prev) => prev + 1);

    // Reset card
    translateX.value = 0;
    translateY.value = 0;
    likeOpacity.value = 0;
    nopeOpacity.value = 0;
    superOpacity.value = 0;
    saveOpacity.value = 0;

    // Prefetch more items
    if (items.length - currentIndex < 5) {
      fetchItems();
    }
  };

  const panGesture = Gesture.Pan()
    .onUpdate((e) => {
      translateX.value = e.translationX;
      translateY.value = e.translationY;

      // Label opacities
      likeOpacity.value = interpolate(e.translationX, [0, SWIPE_THRESHOLD], [0, 1], "clamp");
      nopeOpacity.value = interpolate(e.translationX, [-SWIPE_THRESHOLD, 0], [1, 0], "clamp");
      superOpacity.value = interpolate(e.translationY, [-VERTICAL_THRESHOLD, 0], [1, 0], "clamp");
      saveOpacity.value = interpolate(e.translationY, [0, VERTICAL_THRESHOLD], [0, 1], "clamp");
    })
    .onEnd((e) => {
      // Horizontal swipes
      if (Math.abs(e.translationX) > Math.abs(e.translationY)) {
        if (e.translationX > SWIPE_THRESHOLD) {
          translateX.value = withTiming(SCREEN_WIDTH * 1.5, { duration: 300 });
          runOnJS(onSwipeComplete)("right");
          return;
        } else if (e.translationX < -SWIPE_THRESHOLD) {
          translateX.value = withTiming(-SCREEN_WIDTH * 1.5, { duration: 300 });
          runOnJS(onSwipeComplete)("left");
          return;
        }
      }
      // Vertical swipes
      if (e.translationY < -VERTICAL_THRESHOLD) {
        translateY.value = withTiming(-SCREEN_HEIGHT, { duration: 300 });
        runOnJS(onSwipeComplete)("up");
        return;
      } else if (e.translationY > VERTICAL_THRESHOLD) {
        translateY.value = withTiming(SCREEN_HEIGHT, { duration: 300 });
        runOnJS(onSwipeComplete)("down");
        return;
      }

      // Snap back
      translateX.value = withSpring(0);
      translateY.value = withSpring(0);
      likeOpacity.value = withTiming(0);
      nopeOpacity.value = withTiming(0);
      superOpacity.value = withTiming(0);
      saveOpacity.value = withTiming(0);
    });

  const cardStyle = useAnimatedStyle(() => ({
    transform: [
      { translateX: translateX.value },
      { translateY: translateY.value },
      { rotate: `${translateX.value / 15}deg` },
    ],
  }));

  const nextCardStyle = useAnimatedStyle(() => {
    const scale = interpolate(
      Math.abs(translateX.value) + Math.abs(translateY.value),
      [0, SWIPE_THRESHOLD],
      [0.92, 1],
      "clamp"
    );
    return { transform: [{ scale }] };
  });

  // ── Render States ────────────────────────────────────────────────────
  if (loading && items.length === 0) {
    return (
      <View style={s.center}>
        <ActivityIndicator size="large" color={COLORS.primary} />
        <Text style={s.loadingText}>Finding styles for you...</Text>
      </View>
    );
  }

  if (currentIndex >= items.length) {
    return (
      <View style={s.center}>
        <Ionicons name="checkmark-circle" size={64} color={COLORS.primary} />
        <Text style={s.emptyTitle}>You've seen them all!</Text>
        <Text style={s.emptySubtitle}>
          {stats.total} swipes · {stats.likes} likes · {stats.superlikes} 🔥
        </Text>
        <TouchableOpacity style={s.refreshBtn} onPress={() => fetchItems(true)}>
          <Text style={s.refreshText}>Refresh Feed</Text>
        </TouchableOpacity>
      </View>
    );
  }

  const currentItem = items[currentIndex];
  const nextItem = items[currentIndex + 1];

  return (
    <GestureHandlerRootView style={s.container}>
      {/* Header */}
      <View style={s.header}>
        <Text style={s.title}>Style Swipe 🔥</Text>
        <View style={s.statsRow}>
          <Text style={s.statText}>
            ❤️ {stats.likes} · 🔥 {stats.superlikes}
          </Text>
        </View>
      </View>

      {/* Card Stack */}
      <View style={s.cardContainer}>
        {/* Next Card (behind) */}
        {nextItem && (
          <Animated.View style={[s.card, s.nextCard, nextCardStyle]} key={`next-${nextItem.id}`}>
            <Image source={{ uri: nextItem.image_url }} style={s.cardImage} />
            <View style={s.cardInfo}>
              <Text style={s.cardName} numberOfLines={1}>{nextItem.name}</Text>
            </View>
          </Animated.View>
        )}

        {/* Current Card (swipeable) */}
        <GestureDetector gesture={panGesture}>
          <Animated.View style={[s.card, cardStyle]} key={`card-${currentItem.id}`}>
            {/* Overlay labels */}
            <OverlayLabel text="FIRE" color={COLORS.success} icon="flame" opacity={likeOpacity} />
            <OverlayLabel text="NOPE" color={COLORS.danger} icon="close" opacity={nopeOpacity} />
            <OverlayLabel text="SUPER" color={COLORS.star} icon="star" opacity={superOpacity} />
            <OverlayLabel text="SAVE" color={COLORS.primary} icon="bookmark" opacity={saveOpacity} />

            {/* Fix overlay positions */}
            <View style={{ position: "absolute", top: 60, right: 20, zIndex: 10 }}>
              <OverlayLabel text="FIRE" color={COLORS.success} icon="flame" opacity={likeOpacity} />
            </View>
            <View style={{ position: "absolute", top: 60, left: 20, zIndex: 10 }}>
              <OverlayLabel text="NOPE" color={COLORS.danger} icon="close" opacity={nopeOpacity} />
            </View>

            <Image source={{ uri: currentItem.image_url }} style={s.cardImage} />

            <View style={s.cardInfo}>
              <Text style={s.cardName} numberOfLines={1}>{currentItem.name}</Text>
              <View style={s.tagRow}>
                {currentItem.category && (
                  <View style={s.tag}>
                    <Text style={s.tagText}>{currentItem.category}</Text>
                  </View>
                )}
                {currentItem.brand && (
                  <View style={[s.tag, { backgroundColor: COLORS.primaryDark }]}>
                    <Text style={s.tagText}>{currentItem.brand}</Text>
                  </View>
                )}
                {currentItem.price && (
                  <Text style={s.priceText}>${currentItem.price.toFixed(2)}</Text>
                )}
              </View>
              {currentItem.style_tags && currentItem.style_tags.length > 0 && (
                <View style={s.tagRow}>
                  {currentItem.style_tags.slice(0, 3).map((t) => (
                    <View key={t} style={[s.tag, { backgroundColor: COLORS.card }]}>
                      <Text style={[s.tagText, { color: COLORS.textMuted }]}>{t}</Text>
                    </View>
                  ))}
                </View>
              )}
            </View>
          </Animated.View>
        </GestureDetector>
      </View>

      {/* Bottom action buttons */}
      <View style={s.actions}>
        <TouchableOpacity
          style={[s.actionBtn, { borderColor: COLORS.danger }]}
          onPress={() => {
            translateX.value = withTiming(-SCREEN_WIDTH * 1.5, { duration: 300 });
            onSwipeComplete("left");
          }}
        >
          <Ionicons name="close" size={30} color={COLORS.danger} />
        </TouchableOpacity>

        <TouchableOpacity
          style={[s.actionBtn, s.actionBtnSmall, { borderColor: COLORS.primary }]}
          onPress={() => {
            translateY.value = withTiming(SCREEN_HEIGHT, { duration: 300 });
            onSwipeComplete("down");
          }}
        >
          <Ionicons name="bookmark" size={22} color={COLORS.primary} />
        </TouchableOpacity>

        <TouchableOpacity
          style={[s.actionBtn, s.actionBtnSmall, { borderColor: COLORS.star }]}
          onPress={() => {
            translateY.value = withTiming(-SCREEN_HEIGHT, { duration: 300 });
            onSwipeComplete("up");
          }}
        >
          <Ionicons name="star" size={22} color={COLORS.star} />
        </TouchableOpacity>

        <TouchableOpacity
          style={[s.actionBtn, { borderColor: COLORS.success }]}
          onPress={() => {
            translateX.value = withTiming(SCREEN_WIDTH * 1.5, { duration: 300 });
            onSwipeComplete("right");
          }}
        >
          <Ionicons name="flame" size={30} color={COLORS.success} />
        </TouchableOpacity>
      </View>

      {/* Remaining indicator */}
      <Text style={s.remainingText}>{remaining} items left</Text>
    </GestureHandlerRootView>
  );
}

// ── Styles ─────────────────────────────────────────────────────────────
const s = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: COLORS.bg,
    paddingTop: 50,
  },
  center: {
    flex: 1,
    backgroundColor: COLORS.bg,
    justifyContent: "center",
    alignItems: "center",
    padding: 20,
  },
  header: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    paddingHorizontal: 20,
    marginBottom: 10,
  },
  title: {
    color: COLORS.text,
    fontSize: 22,
    fontWeight: "800",
  },
  statsRow: { flexDirection: "row", alignItems: "center" },
  statText: { color: COLORS.textMuted, fontSize: 14, fontWeight: "600" },
  loadingText: {
    color: COLORS.textMuted,
    marginTop: 12,
    fontSize: 16,
  },
  emptyTitle: {
    color: COLORS.text,
    fontSize: 22,
    fontWeight: "800",
    marginTop: 16,
  },
  emptySubtitle: {
    color: COLORS.textMuted,
    fontSize: 14,
    marginTop: 6,
  },
  refreshBtn: {
    marginTop: 20,
    backgroundColor: COLORS.primary,
    paddingHorizontal: 24,
    paddingVertical: 12,
    borderRadius: 25,
  },
  refreshText: { color: "#fff", fontWeight: "700", fontSize: 15 },

  // Card
  cardContainer: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  card: {
    width: SCREEN_WIDTH * 0.9,
    height: SCREEN_HEIGHT * 0.62,
    backgroundColor: COLORS.surface,
    borderRadius: 24,
    overflow: "hidden",
    position: "absolute",
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.3,
    shadowRadius: 12,
    elevation: 10,
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  nextCard: {
    zIndex: -1,
  },
  cardImage: {
    width: "100%",
    height: "72%",
    backgroundColor: COLORS.card,
  },
  cardInfo: {
    padding: 16,
    flex: 1,
    justifyContent: "center",
  },
  cardName: {
    color: COLORS.text,
    fontSize: 20,
    fontWeight: "700",
    marginBottom: 8,
  },
  tagRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
    marginBottom: 4,
  },
  tag: {
    backgroundColor: COLORS.primary,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 12,
  },
  tagText: {
    color: "#fff",
    fontSize: 11,
    fontWeight: "700",
    textTransform: "uppercase",
  },
  priceText: {
    color: COLORS.star,
    fontSize: 15,
    fontWeight: "800",
  },

  // Actions
  actions: {
    flexDirection: "row",
    justifyContent: "center",
    alignItems: "center",
    gap: 16,
    paddingBottom: 12,
  },
  actionBtn: {
    width: 60,
    height: 60,
    borderRadius: 30,
    borderWidth: 2,
    justifyContent: "center",
    alignItems: "center",
    backgroundColor: COLORS.surface,
  },
  actionBtnSmall: {
    width: 48,
    height: 48,
    borderRadius: 24,
  },
  remainingText: {
    color: COLORS.textMuted,
    textAlign: "center",
    fontSize: 11,
    paddingBottom: 8,
  },
});
