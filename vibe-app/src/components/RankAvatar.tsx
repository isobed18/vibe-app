import React from "react";
import { Image, StyleSheet, Text, View } from "react-native";
import LottieView from "lottie-react-native";

export type RankTier =
  | "iron"
  | "bronze"
  | "silver"
  | "gold"
  | "platinum"
  | "diamond"
  | "master"
  | "grandmaster";

const RANK_LEVEL: Record<RankTier, number> = {
  iron: 1,
  bronze: 2,
  silver: 3,
  gold: 4,
  platinum: 5,
  diamond: 6,
  master: 7,
  grandmaster: 8,
};

const RANK_SOURCES = {
  1: require("../../assets/lottie/rank_lvl1.json"),
  2: require("../../assets/lottie/rank_lvl2.json"),
  3: require("../../assets/lottie/rank_lvl3.json"),
  4: require("../../assets/lottie/rank_lvl4.json"),
  5: require("../../assets/lottie/rank_lvl5.json"),
  6: require("../../assets/lottie/rank_lvl6.json"),
  7: require("../../assets/lottie/rank_lvl7.json"),
  8: require("../../assets/lottie/rank_lvl8.json"),
};

export function rankLabel(tier?: string | null) {
  const raw = tier || "iron";
  return raw.charAt(0).toUpperCase() + raw.slice(1);
}

export function RankAvatar({
  tier = "iron",
  avatarUrl,
  username,
  size = 118,
  animated = true,
}: {
  tier?: string | null;
  avatarUrl?: string | null;
  username?: string | null;
  size?: number;
  animated?: boolean;
}) {
  const safeTier = (tier && tier in RANK_LEVEL ? tier : "iron") as RankTier;
  const level = RANK_LEVEL[safeTier];
  const avatarSize = Math.round(size * 0.42);
  const initial = username?.[0]?.toUpperCase() ?? "?";

  return (
    <View style={[styles.wrap, { width: size, height: size }]}>
      <LottieView
        source={RANK_SOURCES[level as keyof typeof RANK_SOURCES]}
        autoPlay={animated}
        loop={animated}
        progress={animated ? undefined : 1}
        style={{ width: size, height: size }}
      />
      <View
        style={[
          styles.avatar,
          {
            width: avatarSize,
            height: avatarSize,
            borderRadius: avatarSize / 2,
            left: (size - avatarSize) / 2,
            top: (size - avatarSize) / 2,
          },
        ]}
      >
        {avatarUrl ? (
          <Image source={{ uri: avatarUrl }} style={styles.img} />
        ) : (
          <Text style={[styles.initial, { fontSize: Math.max(16, avatarSize * 0.38) }]}>{initial}</Text>
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { alignItems: "center", justifyContent: "center" },
  avatar: {
    position: "absolute",
    overflow: "hidden",
    backgroundColor: "#111827",
    borderWidth: 2,
    borderColor: "rgba(255,255,255,0.9)",
    alignItems: "center",
    justifyContent: "center",
  },
  img: { width: "100%", height: "100%" },
  initial: { color: "#fff", fontWeight: "900" },
});
