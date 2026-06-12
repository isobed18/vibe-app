/**
 * CelebrationContext — global instant-feedback overlay.
 *
 * Any screen can call `celebrate({ kind, title, subtitle })` and a full-screen
 * Lottie moment plays immediately (with haptics). Celebrations queue: if a post
 * triggers "post shared" + "XP" + "badge unlock", they play back-to-back.
 *
 * Kinds:
 *   post    → confetti + success check  (outfit shared)
 *   xp      → XP star                   (+N XP)
 *   levelup → level-up burst            (new level)
 *   badge   → badge unlock              (achievement)
 *   streak  → flame                     (streak milestone / saved)
 *   win     → trophy + fireworks        (battle won)
 *   defeat  → defeat                    (battle lost)
 *   like    → heart burst               (quick, non-blocking)
 */
import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import LottieView from "lottie-react-native";
import * as Haptics from "expo-haptics";
import { Ionicons } from "@expo/vector-icons";
import { playSound, type SoundKind } from "../utils/sounds";
import { useSettings } from "./SettingsContext";

export type CelebrationKind =
  | "post" | "xp" | "levelup" | "badge" | "streak" | "win" | "defeat" | "like" | "stars";

export type Celebration = {
  kind: CelebrationKind;
  title?: string;
  subtitle?: string;
  durationMs?: number;
  /** Only for kind "stars": how many big stars to show (the given rating). */
  count?: number;
};

const SOURCES: Record<CelebrationKind, any> = {
  post: require("../../assets/lottie/success.json"),
  xp: require("../../assets/lottie/xpgain_star.json"),
  levelup: require("../../assets/lottie/levelup.json"),
  badge: require("../../assets/lottie/badge_unlock.json"),
  streak: require("../../assets/lottie/streakflame_orange.json"),
  win: require("../../assets/lottie/trophy_win.json"),
  defeat: require("../../assets/lottie/defeat.json"),
  like: require("../../assets/lottie/heartlike_burst.json"),
  stars: null, // rendered as a custom star row with light effects
};

const LIGHT_EFFECT = require("../../assets/lottie/lighteffect.json");

const CONFETTI = require("../../assets/lottie/confetti.json");
const FIREWORKS = require("../../assets/lottie/fireworkburst_win.json");

const DEFAULT_DURATION: Record<CelebrationKind, number> = {
  post: 2200,
  xp: 1800,
  levelup: 2400,
  badge: 2600,
  streak: 2000,
  win: 3000,
  defeat: 2400,
  like: 900,
  stars: 2300,
};

// Full-screen backdrop layer behind the main animation, per kind.
const BACKDROP: Partial<Record<CelebrationKind, any>> = {
  post: CONFETTI,
  win: FIREWORKS,
  levelup: CONFETTI,
  badge: CONFETTI,
};

const HAPTIC: Record<CelebrationKind, () => void> = {
  post: () => Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success),
  xp: () => Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light),
  levelup: () => Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success),
  badge: () => Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success),
  streak: () => Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium),
  win: () => Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success),
  defeat: () => Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning),
  like: () => Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light),
  stars: () => Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium),
};

const SOUND: Record<CelebrationKind, SoundKind> = {
  post: "success",
  xp: "xp",
  levelup: "badge",
  badge: "badge",
  streak: "streak",
  win: "win",
  defeat: "defeat",
  like: "like",
  stars: "star",
};

type Ctx = { celebrate: (c: Celebration) => void };

const CelebrationCtx = createContext<Ctx>({ celebrate: () => {} });

export function useCelebration() {
  return useContext(CelebrationCtx);
}

function StarCascade({ count }: { count: number }) {
  const safeCount = Math.max(1, Math.min(count || 1, 5));
  const [visible, setVisible] = useState(0);

  useEffect(() => {
    setVisible(0);
    const timers = Array.from({ length: safeCount }, (_, i) =>
      setTimeout(() => {
        setVisible(i + 1);
        Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
      }, i * 260),
    );
    return () => timers.forEach(clearTimeout);
  }, [safeCount]);

  return (
    <View style={s.starRow}>
      {Array.from({ length: safeCount }).map((_, i) => (
        <View key={i} style={[s.starCell, i >= visible && s.starCellHidden]}>
          {i < visible && (
            <>
              <LottieView
                key={`light-${visible}-${i}`}
                source={LIGHT_EFFECT}
                autoPlay
                loop={false}
                style={s.starLight}
              />
              <Ionicons name="star" size={56} color="#fbbf24" style={s.starIcon} />
            </>
          )}
        </View>
      ))}
    </View>
  );
}

export function CelebrationProvider({ children }: { children: React.ReactNode }) {
  const { colors } = useSettings();
  const [current, setCurrent] = useState<Celebration | null>(null);
  const queue = useRef<Celebration[]>([]);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Dedupe: the same moment can be reported twice (e.g. badge unlock comes both
  // in the post-creation response and as a live notification).
  const recent = useRef<Map<string, number>>(new Map());

  const playNext = useCallback(() => {
    const next = queue.current.shift() ?? null;
    setCurrent(next);
    if (next) {
      HAPTIC[next.kind]?.();
      playSound(SOUND[next.kind]);
      timer.current = setTimeout(playNext, next.durationMs ?? DEFAULT_DURATION[next.kind]);
    }
  }, []);

  const celebrate = useCallback((c: Celebration) => {
    if (c.kind !== "like" && c.kind !== "stars") {
      const key = `${c.kind}|${c.title ?? ""}`;
      const now = Date.now();
      const last = recent.current.get(key);
      if (last && now - last < 15_000) return;
      recent.current.set(key, now);
    }
    queue.current.push(c);
    setCurrent((cur) => {
      if (cur) return cur; // already playing — queued
      const next = queue.current.shift()!;
      HAPTIC[next.kind]?.();
      playSound(SOUND[next.kind]);
      timer.current = setTimeout(playNext, next.durationMs ?? DEFAULT_DURATION[next.kind]);
      return next;
    });
  }, [playNext]);

  const skip = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    playNext();
  }, [playNext]);

  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);

  const quick = current?.kind === "like" || current?.kind === "stars";
  const backdrop = current ? BACKDROP[current.kind] : null;

  return (
    <CelebrationCtx.Provider value={{ celebrate }}>
      <View style={{ flex: 1 }}>
        {children}
        {current && (
          <Pressable
            style={[s.overlay, quick ? null : s.overlayDim]}
            pointerEvents={quick ? "none" : "auto"}
            onPress={quick ? undefined : skip}
          >
            {backdrop && (
              <View style={s.backdrop} pointerEvents="none">
                <LottieView source={backdrop} autoPlay loop={false} style={StyleSheet.absoluteFill} />
              </View>
            )}
            {current.kind === "stars" ? (
              <StarCascade count={current.count ?? 1} />
            ) : (
              <LottieView
                key={`${current.kind}-${current.title ?? ""}`}
                source={SOURCES[current.kind]}
                autoPlay
                loop={false}
                style={quick ? s.lottieSmall : s.lottie}
              />
            )}
            {!quick && !!current.title && (
              <Text style={[s.title, { color: "#fff" }]}>{current.title}</Text>
            )}
            {!quick && !!current.subtitle && (
              <Text style={[s.subtitle, { color: "rgba(255,255,255,0.85)" }]}>{current.subtitle}</Text>
            )}
            {!quick && (
              <Text style={s.dismissHint}>devam etmek için dokun</Text>
            )}
          </Pressable>
        )}
      </View>
    </CelebrationCtx.Provider>
  );
}

const s = StyleSheet.create({
  overlay: {
    ...StyleSheet.absoluteFillObject,
    alignItems: "center",
    justifyContent: "center",
    zIndex: 9999,
    elevation: 9999,
  },
  overlayDim: { backgroundColor: "rgba(0,0,0,0.72)" },
  backdrop: { ...StyleSheet.absoluteFillObject },
  lottie: { width: 220, height: 220 },
  lottieSmall: { width: 160, height: 160 },
  starRow: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 2 },
  starCell: { width: 68, height: 68, alignItems: "center", justifyContent: "center" },
  starCellHidden: { opacity: 0 },
  starLight: { position: "absolute", width: 150, height: 150 },
  starIcon: {
    textShadowColor: "rgba(0,0,0,0.55)",
    textShadowOffset: { width: 0, height: 2 },
    textShadowRadius: 6,
  },
  title: { fontSize: 22, fontWeight: "900", marginTop: 6, textAlign: "center", paddingHorizontal: 24 },
  subtitle: { fontSize: 14, fontWeight: "600", marginTop: 6, textAlign: "center", paddingHorizontal: 32 },
  dismissHint: {
    position: "absolute",
    bottom: 48,
    color: "rgba(255,255,255,0.45)",
    fontSize: 12,
    fontWeight: "600",
  },
});
