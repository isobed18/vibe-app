/**
 * WeekStreakBar — 7-fire outfit-post streak component.
 *
 * Renders Mon–Sun as fire icons. Each day has one of 4 states:
 *   posted  → 🔥 orange fire (full)
 *   frozen  → 🔵 blue/icy fire (save was used to protect this day)
 *   missed  → grey outline
 *   future  → dim grey (upcoming day)
 *   today   → highlighted ring, dim if not yet posted
 *
 * Data shape from GET /users/me/streak:
 * {
 *   week_key: "2026-W22",
 *   post_streak: 5,
 *   longest_post_streak: 12,
 *   saves_remaining: 1,
 *   days: [
 *     { date: "2026-05-25", weekday: 0, status: "posted"|"frozen"|"missed"|"future"|"today" },
 *     ...7 items
 *   ]
 * }
 */

import React, { useCallback, useEffect, useState } from "react";
import {
  View,
  Text,
  StyleSheet,
  ActivityIndicator,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import LottieView from "lottie-react-native";
import { streakApi } from "../services/api";
import { useFocusEffect } from "expo-router";
import { useSettings } from "../context/SettingsContext";
import { colorWithAlpha } from "../constants/config";

const DAY_LABELS = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"];

type DayStatus = "posted" | "frozen" | "missed" | "future" | "today";

type StreakDay = {
  date: string;
  weekday: number;
  status: DayStatus;
};

type StreakData = {
  week_key: string;
  post_streak: number;
  longest_post_streak: number;
  saves_remaining: number;
  days: StreakDay[];
};

function FireIcon({ status, isToday, primaryColor }: { status: DayStatus; isToday: boolean; primaryColor: string }) {
  // A real flame ONLY on days the user posted (orange) or saved (blue).
  // Every other day shows a neutral empty circle — never a faded/dim flame.
  if (status === "posted") {
    return (
      <View style={fireWrap.base}>
        <Ionicons name="flame" size={30} color="#f97316" />
      </View>
    );
  }
  if (status === "frozen") {
    // Streak save → blue flame.
    return (
      <View style={fireWrap.base}>
        <Ionicons name="flame" size={30} color="#38bdf8" />
      </View>
    );
  }
  // missed / future / today-not-yet-posted → empty circle (today gets a ring).
  return (
    <View
      style={[
        fireWrap.empty,
        isToday && { borderColor: primaryColor, borderWidth: 2, backgroundColor: colorWithAlpha(primaryColor, 0.1) },
      ]}
    >
      {isToday ? (
        <Ionicons name="add" size={18} color={primaryColor} />
      ) : (
        <View style={fireWrap.dot} />
      )}
    </View>
  );
}

const fireWrap = StyleSheet.create({
  base: { width: 36, height: 36, justifyContent: "center", alignItems: "center" },
  empty: {
    width: 36, height: 36, borderRadius: 18,
    borderWidth: 1, borderColor: "rgba(255,255,255,0.12)",
    justifyContent: "center", alignItems: "center",
  },
  dot: { width: 6, height: 6, borderRadius: 3, backgroundColor: "rgba(255,255,255,0.18)" },
});

interface Props {
  /** If true, data is auto-fetched and refreshed on focus. Default true. */
  autoFetch?: boolean;
  /** Externally provided streak data (skip the fetch if provided). */
  data?: StreakData;
  /** Called after a successful fetch — parent can mirror the data. */
  onData?: (data: StreakData) => void;
}

export function WeekStreakBar({ autoFetch = true, data: externalData, onData }: Props) {
  const { colors } = useSettings();
  const [data, setData] = useState<StreakData | null>(externalData ?? null);
  const [loading, setLoading] = useState(autoFetch && !externalData);
  const [error, setError] = useState(false);

  const load = useCallback(async () => {
    if (!autoFetch) return;
    try {
      setError(false);
      const { data: d } = await streakApi.week();
      setData(d);
      onData?.(d);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }, [autoFetch, onData]);

  useFocusEffect(useCallback(() => { load(); }, [load]));

  useEffect(() => {
    if (externalData) setData(externalData);
  }, [externalData]);

  if (loading) {
    return (
      <View style={{ padding: 16, alignItems: "center" }}>
        <ActivityIndicator size="small" color={colors.primary} />
      </View>
    );
  }

  if (error || !data) {
    return null; // silent fail — streak is a bonus feature
  }

  const todayPosted = data.days.some((d) => d.status === "posted" && isToday(d.date));

  return (
    <View style={[styles.container, { backgroundColor: colors.card, borderColor: colors.border }]}>
      {/* Header row */}
      <View style={styles.header}>
        <View style={styles.streakPill}>
          {data.post_streak > 0 ? (
            // Paused frame of the streak flame — a still image, not an animation,
            // so the profile stays calm while reusing the same flame artwork.
            <LottieView
              source={require("../../assets/lottie/streakflame_orange.json")}
              autoPlay={false}
              loop={false}
              progress={0.55}
              style={styles.fireLottie}
            />
          ) : (
            <Text style={styles.fireEmoji}>🔥</Text>
          )}
          <Text style={styles.streakCount}>{data.post_streak}</Text>
          <Text style={[styles.streakLabel, { color: colors.textMuted }]}> günlük seri</Text>
        </View>
        <View style={styles.savesPill}>
          <Text style={styles.savesText}>🧊 {data.saves_remaining} joker</Text>
        </View>
      </View>

      {/* 7 fire icons */}
      <View style={styles.daysRow}>
        {data.days.map((day) => {
          return (
            <View key={day.date} style={styles.dayCell}>
              <FireIcon status={day.status} isToday={day.status === "today"} primaryColor={colors.primary} />
              <Text
                style={[
                  styles.dayLabel,
                  { color: colors.textMuted },
                  day.status === "posted" && styles.dayLabelActive,
                  day.status === "frozen" && styles.dayLabelFrozen,
                  day.status === "today" && { color: colors.primary, fontWeight: "700" },
                ]}
              >
                {DAY_LABELS[day.weekday]}
              </Text>
            </View>
          );
        })}
      </View>

      {/* Motivational sub-line */}
      <Text style={[styles.hint, { color: colors.textMuted }]}>
        {todayPosted
          ? "Bugün kombinini paylaştın ✅"
          : data.saves_remaining > 0
          ? `Bugün paylaş — ${data.saves_remaining} jokerin var`
          : "Bugün paylaş, seriyi koru!"}
      </Text>
    </View>
  );
}

function isToday(dateStr: string): boolean {
  const today = new Date();
  const d = new Date(dateStr);
  return (
    today.getFullYear() === d.getFullYear() &&
    today.getMonth() === d.getMonth() &&
    today.getDate() === d.getDate()
  );
}

// Static styles that don't depend on theme (theme-sensitive ones are inline)
const styles = StyleSheet.create({
  container: {
    borderRadius: 16,
    padding: 16,
    borderWidth: 1,
    marginBottom: 14,
  },
  header: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    marginBottom: 14,
  },
  streakPill: {
    flexDirection: "row",
    alignItems: "center",
  },
  fireEmoji: { fontSize: 18 },
  fireLottie: { width: 34, height: 34, marginRight: -2 },
  streakCount: {
    color: "#f97316",
    fontWeight: "800",
    fontSize: 22,
    marginLeft: 4,
  },
  streakLabel: {
    fontSize: 13,
    fontWeight: "500",
  },
  savesPill: {
    backgroundColor: "rgba(56,189,248,0.1)",
    borderRadius: 20,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderWidth: 1,
    borderColor: "rgba(56,189,248,0.3)",
  },
  savesText: {
    color: "#38bdf8",
    fontSize: 12,
    fontWeight: "600",
  },
  daysRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    marginBottom: 12,
  },
  dayCell: {
    alignItems: "center",
    gap: 4,
  },
  dayLabel: {
    fontSize: 10,
    fontWeight: "500",
  },
  dayLabelActive: {
    color: "#f97316",
    fontWeight: "700",
  },
  dayLabelFrozen: {
    color: "#38bdf8",
    fontWeight: "700",
  },
  hint: {
    fontSize: 12,
    textAlign: "center",
    fontStyle: "italic",
  },
});
