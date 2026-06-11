import React from "react";
import { StyleProp, StyleSheet, View, ViewStyle } from "react-native";
import LottieView from "lottie-react-native";

type MotionPreset = "sparkle" | "pulse";

type MotionAccentProps = {
  preset?: MotionPreset;
  size?: number;
  loop?: boolean;
  autoPlay?: boolean;
  style?: StyleProp<ViewStyle>;
};

const SOURCES = {
  sparkle: require("../../../assets/lottie/sparkle-burst.json"),
  pulse: require("../../../assets/lottie/soft-pulse.json"),
};

export function MotionAccent({
  preset = "sparkle",
  size = 96,
  loop = true,
  autoPlay = true,
  style,
}: MotionAccentProps) {
  return (
    <View pointerEvents="none" style={[styles.wrap, { width: size, height: size }, style]}>
      <LottieView
        source={SOURCES[preset]}
        autoPlay={autoPlay}
        loop={loop}
        style={{ width: size, height: size }}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    alignItems: "center",
    justifyContent: "center",
  },
});
