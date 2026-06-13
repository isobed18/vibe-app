import React, { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  Dimensions,
  Image,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import * as Haptics from "expo-haptics";
import { useFocusEffect } from "expo-router";
import {
  Gesture,
  GestureDetector,
  GestureHandlerRootView,
} from "react-native-gesture-handler";
import Animated, {
  interpolate,
  runOnJS,
  type SharedValue,
  useAnimatedStyle,
  useSharedValue,
  withSpring,
  withTiming,
} from "react-native-reanimated";
import { COLORS, normalizeMediaUrl } from "../../src/constants/config";
import { swipeApi } from "../../src/services/api";
import { useSettings } from "../../src/context/SettingsContext";

const { width: SCREEN_WIDTH, height: SCREEN_HEIGHT } = Dimensions.get("window");
const SWIPE_THRESHOLD = SCREEN_WIDTH * 0.25;

type SwipeItemType = {
  id: string;
  name: string;
  description: string | null;
  image_url: string;
  category: string | null;
  brand: string | null;
  style_tags: string[] | null;
  colors: string[] | null;
  price: number | null;
};

type SwipeDirection = "left" | "right" | "down";

function OverlayLabel({
  text,
  color,
  icon,
  opacity,
  side,
}: {
  text: string;
  color: string;
  icon: keyof typeof Ionicons.glyphMap;
  opacity: SharedValue<number>;
  side: "left" | "right";
}) {
  const { colors } = useSettings();
  const s = getStyles(colors);
  const style = useAnimatedStyle(() => ({
    opacity: opacity.value,
  }));

  return (
    <Animated.View
      style={[
        s.overlayLabel,
        side === "left" ? s.overlayLeft : s.overlayRight,
        { borderColor: color },
        style,
      ]}
    >
      <Ionicons name={icon} size={26} color={color} />
      <Text style={[s.overlayText, { color }]}>{text}</Text>
    </Animated.View>
  );
}

export default function StyleSwipeScreen() {
  const { colors } = useSettings();
  const s = getStyles(colors);

  const [items, setItems] = useState<SwipeItemType[]>([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [loading, setLoading] = useState(true);
  const [remaining, setRemaining] = useState(0);
  const [dailyRemaining, setDailyRemaining] = useState<number | null>(null);
  const [dailyLimit, setDailyLimit] = useState(40);
  const [stats, setStats] = useState({ likes: 0, total: 0 });

  const translateX = useSharedValue(0);
  const translateY = useSharedValue(0);
  const likeOpacity = useSharedValue(0);
  const nopeOpacity = useSharedValue(0);
  const saveOpacity = useSharedValue(0);

  // 10-item batches; the deck is deterministic server-side (already-swiped
  // items never reappear), so refetching CONTINUES from where the user left.
  const fetchItems = async (reset = false) => {
    try {
      if (reset) setLoading(true);
      const { data } = await swipeApi.feed(10);
      if (reset) {
        setItems(data.items);
        setCurrentIndex(0);
      } else {
        setItems((prev) => {
          const knownIds = new Set(prev.map((item) => item.id));
          const fresh = data.items.filter((item: SwipeItemType) => !knownIds.has(item.id));
          return [...prev, ...fresh];
        });
      }
      setRemaining(data.remaining);
      if (typeof data.daily_remaining === "number") setDailyRemaining(data.daily_remaining);
      if (typeof data.daily_limit === "number") setDailyLimit(data.daily_limit);
    } catch (error) {
      console.error("Swipe feed error:", error);
    } finally {
      setLoading(false);
    }
  };

  const fetchStats = async () => {
    try {
      const { data } = await swipeApi.stats();
      setStats({ likes: data.likes, total: data.total_swipes });
    } catch {
      setStats({ likes: 0, total: 0 });
    }
  };

  useFocusEffect(
    useCallback(() => {
      // Continue from where we left off — only do a full load when the deck
      // is empty (first open). No reshuffle on every focus.
      if (items.length === 0) fetchItems(true);
      fetchStats();
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [])
  );

  const resetMotion = () => {
    translateX.value = 0;
    translateY.value = 0;
    likeOpacity.value = 0;
    nopeOpacity.value = 0;
    saveOpacity.value = 0;
  };

  const onSwipeComplete = async (direction: SwipeDirection) => {
    const item = items[currentIndex];
    if (!item) return;

    const action = direction === "right" ? "like" : direction === "down" ? "save" : "dislike";

    try {
      await swipeApi.swipe(item.id, action);
      if (action === "save") {
        Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {});
      }
      setStats((prev) => ({
        total: prev.total + 1,
        likes: action === "like" ? prev.likes + 1 : prev.likes,
      }));
      setDailyRemaining((d) => (d === null ? d : Math.max(0, d - 1)));
    } catch (error: any) {
      if (error?.response?.status === 429) setDailyRemaining(0);
      console.error("Swipe action error:", error);
    }

    setCurrentIndex((prev) => prev + 1);
    resetMotion();

    if (items.length - currentIndex < 5) {
      fetchItems();
    }
  };

  const panGesture = Gesture.Pan()
    .onUpdate((event) => {
      translateX.value = event.translationX;
      // Downward drag = save: only when mostly vertical.
      const vertical = event.translationY > Math.abs(event.translationX);
      translateY.value = vertical ? event.translationY : 0;
      likeOpacity.value = interpolate(event.translationX, [0, SWIPE_THRESHOLD], [0, 1], "clamp");
      nopeOpacity.value = interpolate(event.translationX, [-SWIPE_THRESHOLD, 0], [1, 0], "clamp");
      saveOpacity.value = vertical
        ? interpolate(event.translationY, [0, SWIPE_THRESHOLD], [0, 1], "clamp")
        : 0;
    })
    .onEnd((event) => {
      const vertical = event.translationY > Math.abs(event.translationX);
      if (vertical && event.translationY > SWIPE_THRESHOLD) {
        translateY.value = withTiming(SCREEN_HEIGHT, { duration: 260 }, (finished) => {
          if (finished) runOnJS(onSwipeComplete)("down");
        });
        return;
      }
      if (event.translationX > SWIPE_THRESHOLD) {
        translateX.value = withTiming(SCREEN_WIDTH * 1.5, { duration: 260 }, (finished) => {
          if (finished) runOnJS(onSwipeComplete)("right");
        });
        return;
      }
      if (event.translationX < -SWIPE_THRESHOLD) {
        translateX.value = withTiming(-SCREEN_WIDTH * 1.5, { duration: 260 }, (finished) => {
          if (finished) runOnJS(onSwipeComplete)("left");
        });
        return;
      }

      translateX.value = withSpring(0);
      translateY.value = withSpring(0);
      likeOpacity.value = withTiming(0);
      nopeOpacity.value = withTiming(0);
      saveOpacity.value = withTiming(0);
    });

  const cardStyle = useAnimatedStyle(() => ({
    transform: [
      { translateX: translateX.value },
      { translateY: translateY.value },
      { rotate: `${translateX.value / 16}deg` },
    ],
  }));

  const saveBadgeStyle = useAnimatedStyle(() => ({
    opacity: saveOpacity.value,
  }));

  const nextCardStyle = useAnimatedStyle(() => {
    const scale = interpolate(
      Math.abs(translateX.value),
      [0, SWIPE_THRESHOLD],
      [0.94, 1],
      "clamp"
    );
    return { transform: [{ scale }] };
  });

  const swipeByButton = (direction: SwipeDirection) => {
    if (direction === "down") {
      saveOpacity.value = withTiming(1, { duration: 120 });
      translateY.value = withTiming(SCREEN_HEIGHT, { duration: 280 }, (finished) => {
        if (finished) runOnJS(onSwipeComplete)("down");
      });
    } else {
      if (direction === "right") {
        likeOpacity.value = withTiming(1, { duration: 120 });
      } else {
        nopeOpacity.value = withTiming(1, { duration: 120 });
      }
      translateX.value = withTiming(
        direction === "right" ? SCREEN_WIDTH * 1.5 : -SCREEN_WIDTH * 1.5,
        { duration: 280 },
        (finished) => {
          if (finished) runOnJS(onSwipeComplete)(direction);
        }
      );
    }
  };

  if (loading && items.length === 0) {
    return (
      <View style={s.center}>
        <ActivityIndicator size="large" color={colors.primary} />
        <Text style={s.loadingText}>Loading style cards...</Text>
      </View>
    );
  }

  // Daily budget reached → calm stop screen, come back tomorrow.
  if (dailyRemaining !== null && dailyRemaining <= 0) {
    return (
      <View style={s.center}>
        <Ionicons name="moon" size={64} color={colors.primary} />
        <Text style={s.emptyTitle}>Günlük swipe limitin doldu</Text>
        <Text style={s.emptySubtitle}>
          Bugün {dailyLimit} parça değerlendirdin — stil profilin güncellendi. Yarın yeni parçalarla devam!
        </Text>
      </View>
    );
  }

  if (currentIndex >= items.length) {
    return (
      <View style={s.center}>
        <Ionicons name="checkmark-circle" size={64} color={colors.primary} />
        <Text style={s.emptyTitle}>No more styles right now</Text>
        <Text style={s.emptySubtitle}>
          {stats.total} decisions, {stats.likes} saved as your style signal
        </Text>
        <TouchableOpacity style={s.refreshButton} onPress={() => fetchItems(true)}>
          <Text style={s.refreshText}>Refresh</Text>
        </TouchableOpacity>
      </View>
    );
  }

  const currentItem = items[currentIndex];
  const nextItem = items[currentIndex + 1];

  return (
    <GestureHandlerRootView style={s.container}>
      <View style={s.header}>
        <View>
          <Text style={s.question}>Which style feels more like you?</Text>
          <Text style={s.subQuestion}>Swipe right for yes, left for no.</Text>
        </View>
        <Text style={s.statText}>{stats.likes}/{stats.total}</Text>
      </View>

      <View style={s.cardContainer}>
        {nextItem && (
          <Animated.View style={[s.card, s.nextCard, nextCardStyle]} key={`next-${nextItem.id}`}>
            <Image source={{ uri: normalizeMediaUrl(nextItem.image_url) ?? nextItem.image_url }} style={s.cardImage} />
          </Animated.View>
        )}

        <GestureDetector gesture={panGesture}>
          <Animated.View style={[s.card, cardStyle]} key={`card-${currentItem.id}`}>
            <OverlayLabel
              text="NO"
              color={colors.danger}
              icon="close"
              opacity={nopeOpacity}
              side="left"
            />
            <OverlayLabel
              text="YES"
              color={colors.success}
              icon="checkmark"
              opacity={likeOpacity}
              side="right"
            />
            <Animated.View style={[s.saveBadge, saveBadgeStyle]}>
              <Ionicons name="bookmark" size={24} color={colors.primary} />
              <Text style={[s.overlayText, { color: colors.primary }]}>KAYDET</Text>
            </Animated.View>

            <Image source={{ uri: normalizeMediaUrl(currentItem.image_url) ?? currentItem.image_url }} style={s.cardImage} />

            <View style={s.cardInfo}>
              <Text style={s.cardName} numberOfLines={2}>
                {currentItem.name}
              </Text>
              {currentItem.description ? (
                <Text style={s.cardDesc} numberOfLines={2}>
                  {currentItem.description}
                </Text>
              ) : null}
              <View style={s.tagRow}>
                {currentItem.category && (
                  <View style={s.tag}>
                    <Text style={s.tagText}>{currentItem.category}</Text>
                  </View>
                )}
                {currentItem.style_tags?.slice(0, 4).map((tag) => (
                  <View key={tag} style={[s.tag, s.mutedTag]}>
                    <Text style={[s.tagText, s.mutedTagText]}>{tag}</Text>
                  </View>
                ))}
              </View>
            </View>
          </Animated.View>
        </GestureDetector>
      </View>

      <View style={s.actions}>
        <TouchableOpacity
          accessibilityRole="button"
          accessibilityLabel="No"
          style={[s.actionButton, { borderColor: colors.danger }]}
          onPress={() => swipeByButton("left")}
        >
          <Ionicons name="close" size={32} color={colors.danger} />
        </TouchableOpacity>

        <TouchableOpacity
          accessibilityRole="button"
          accessibilityLabel="Kaydet"
          style={[s.actionButton, s.saveActionButton, { borderColor: colors.primary }]}
          onPress={() => swipeByButton("down")}
        >
          <Ionicons name="bookmark-outline" size={26} color={colors.primary} />
        </TouchableOpacity>

        <TouchableOpacity
          accessibilityRole="button"
          accessibilityLabel="Yes"
          style={[s.actionButton, { borderColor: colors.success }]}
          onPress={() => swipeByButton("right")}
        >
          <Ionicons name="checkmark" size={34} color={colors.success} />
        </TouchableOpacity>
      </View>

      <Text style={s.remainingText}>
        {dailyRemaining !== null ? `Bugün ${dailyRemaining}/${dailyLimit} hak` : `${remaining} styles left`} · aşağı kaydır = kaydet
      </Text>
    </GestureHandlerRootView>
  );
}

const getStyles = (colors: any) => StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: colors.bg,
    paddingTop: 50,
  },
  center: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    padding: 20,
    backgroundColor: colors.bg,
  },
  loadingText: {
    marginTop: 12,
    color: colors.textMuted,
    fontSize: 16,
  },
  header: {
    minHeight: 72,
    paddingHorizontal: 20,
    marginBottom: 8,
    flexDirection: "row",
    alignItems: "flex-start",
    justifyContent: "space-between",
    gap: 12,
  },
  question: {
    color: colors.text,
    fontSize: 22,
    fontWeight: "800",
    maxWidth: SCREEN_WIDTH * 0.72,
  },
  subQuestion: {
    marginTop: 4,
    color: colors.textMuted,
    fontSize: 14,
    fontWeight: "600",
  },
  statText: {
    color: colors.textMuted,
    fontSize: 14,
    fontWeight: "700",
    paddingTop: 4,
  },
  cardContainer: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  card: {
    position: "absolute",
    width: SCREEN_WIDTH * 0.9,
    height: SCREEN_HEIGHT * 0.62,
    overflow: "hidden",
    borderRadius: 22,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.28,
    shadowRadius: 12,
    elevation: 10,
  },
  nextCard: {
    zIndex: -1,
  },
  cardImage: {
    width: "100%",
    height: "72%",
    backgroundColor: colors.card,
  },
  cardInfo: {
    flex: 1,
    padding: 16,
    justifyContent: "center",
  },
  cardName: {
    marginBottom: 4,
    color: colors.text,
    fontSize: 21,
    fontWeight: "800",
  },
  cardDesc: {
    marginBottom: 10,
    color: colors.textMuted,
    fontSize: 13,
    lineHeight: 18,
  },
  tagRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
  },
  tag: {
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 8,
    backgroundColor: colors.primary,
  },
  mutedTag: {
    backgroundColor: colors.card,
  },
  tagText: {
    color: "#fff",
    fontSize: 11,
    fontWeight: "800",
    textTransform: "uppercase",
  },
  mutedTagText: {
    color: colors.textMuted,
  },
  overlayLabel: {
    position: "absolute",
    top: 38,
    zIndex: 10,
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: 8,
    borderWidth: 3,
    backgroundColor: "rgba(0,0,0,0.62)",
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  overlayLeft: {
    left: 18,
  },
  overlayRight: {
    right: 18,
  },
  overlayText: {
    fontSize: 22,
    fontWeight: "900",
    letterSpacing: 0,
  },
  saveBadge: {
    position: "absolute",
    bottom: 110,
    alignSelf: "center",
    zIndex: 10,
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: 8,
    borderWidth: 3,
    borderColor: colors.primary,
    backgroundColor: "rgba(0,0,0,0.62)",
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  saveActionButton: {
    width: 52,
    height: 52,
    borderRadius: 26,
  },
  actions: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 22,
    paddingBottom: 12,
  },
  actionButton: {
    width: 64,
    height: 64,
    borderRadius: 32,
    borderWidth: 2,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.surface,
  },
  remainingText: {
    paddingBottom: 8,
    color: colors.textMuted,
    textAlign: "center",
    fontSize: 11,
  },
  emptyTitle: {
    marginTop: 16,
    color: colors.text,
    fontSize: 22,
    fontWeight: "800",
  },
  emptySubtitle: {
    marginTop: 8,
    color: colors.textMuted,
    fontSize: 14,
    textAlign: "center",
  },
  refreshButton: {
    marginTop: 20,
    paddingHorizontal: 24,
    paddingVertical: 12,
    borderRadius: 8,
    backgroundColor: colors.primary,
  },
  refreshText: {
    color: "#fff",
    fontSize: 15,
    fontWeight: "800",
  },
});
