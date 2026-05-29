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
  TouchableOpacity,
  ActivityIndicator,
} from "react-native";
import { COLORS } from "../constants/config";
import { streakApi } from "../services/api";
import { useFocusEffect } from "expo-router";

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

function FireIcon({ status, isToday }: { status: DayStatus; isToday: boolean }) {
  const size = 28;

  if (status === "posted") {
    return (
      <Text style={{ fontSize: size, lineHeight: size + 4 }}>🔥</Text>
    );
  }
  if (status === "frozen") {
    return (
      <Text style={{ fontSize: size, lineHeight: size + 4 }}>🧊</Text>
    );
  }
  // missed / future / today (not yet posted)
  return (
    <View
      style={[
        fc.emptyFire,
        isToday && fc.todayRing,
        status === "future" && { opacity: 0.3 },
        status === "missed" && { opacity: 0.5 },
      ]}
    >
      <Text style={[fc.emptyText, isToday && { color: COLORS.primary }]}>🔥</Text>
    </View>
  );
}

const fc = StyleSheet.create({
  emptyFire: {
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: "rgba(255,255,255,0.04)",
    justifyContent: "center",
    alignItems: "center",
  },
  todayRing: {
    borderWidth: 2,
    borderColor: COLORS.primary,
    backgroundColor: "rgba(168,85,247,0.08)",
  },
  emptyText: {
    fontSize: 22,
    lineHeight: 26,
    opacity: 0.3,
  },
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
      <View style={s.container}>
        <ActivityIndicator size="small" color={COLORS.primary} />
      </View>
    );
  }

  if (error || !data) {
    return null; // silent fail — streak is a bonus feature
  }

  const todayPosted = data.days.some((d) => d.status === "posted" && isToday(d.date));

  return (
    <View style={s.container}>
      {/* Header row */}
      <View style={s.header}>
        <View style={s.streakPill}>
          <Text style={s.fireEmoji}>🔥</Text>
          <Text style={s.streakCount}>{data.post_streak}</Text>
          <Text style={s.streakLabel}> günlük seri</Text>
        </View>
        <View style={s.savesPill}>
          <Text style={s.savesText}>🧊 {data.saves_remaining} joker</Text>
        </View>
      </View>

      {/* 7 fire icons */}
      <View style={s.daysRow}>
        {data.days.map((day) => {
          const isCurrentDay = day.status === "today" || (day.status === "posted" && isToday(day.date));
          return (
            <View key={day.date} style={s.dayCell}>
              <FireIcon status={day.status} isToday={day.status === "today"} />
              <Text
                style={[
                  s.dayLabel,
                  day.status === "posted" && s.dayLabelActive,
                  day.status === "frozen" && s.dayLabelFrozen,
                  day.status === "today" && s.dayLabelToday,
                ]}
              >
                {DAY_LABELS[day.weekday]}
              </Text>
            </View>
          );
        })}
      </View>

      {/* Motivational sub-line */}
      <Text style={s.hint}>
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

const s = StyleSheet.create({
  container: {
    backgroundColor: COLORS.card,
    borderRadius: 16,
    padding: 16,
    borderWidth: 1,
    borderColor: COLORS.border,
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
  streakCount: {
    color: "#f97316",
    fontWeight: "800",
    fontSize: 22,
    marginLeft: 4,
  },
  streakLabel: {
    color: COLORS.textMuted,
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
    color: COLORS.textMuted,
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
  dayLabelToday: {
    color: COLORS.primary,
    fontWeight: "700",
  },
  hint: {
    color: COLORS.textMuted,
    fontSize: 12,
    textAlign: "center",
    fontStyle: "italic",
  },
});
