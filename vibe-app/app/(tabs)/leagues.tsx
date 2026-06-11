import React, { useCallback, useState } from "react";
import {
  View, Text, FlatList, StyleSheet, TouchableOpacity, TextInput,
  Modal, Alert, ActivityIndicator, ScrollView, RefreshControl,
} from "react-native";
import { leaguesApi, vibesApi, seasonsApi } from "../../src/services/api";
import { colorWithAlpha } from "../../src/constants/config";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect } from "expo-router";
import { useAuth } from "../../src/context/AuthContext";
import { useLeagueSocket } from "../../src/context/SocketContext";
import { useSettings } from "../../src/context/SettingsContext";

// ─── Types ────────────────────────────────────────────────────────────────────

type RankTier = "iron" | "bronze" | "silver" | "gold" | "platinum" | "diamond";

type League = {
  id: string;
  name: string;
  description: string | null;
  league_type: string;
  join_code: string | null;
  max_members: number;
  member_count: number;
  is_rank_league?: boolean;
  rank_tier_requirement?: RankTier | null;
};

type Member = {
  user_id: string;
  username: string;
  points: number;
  rank: number | null;
  wins: number;
  losses: number;
  rank_tier?: RankTier;
};

type Matchup = {
  id: string;
  challenger_username: string;
  opponent_username: string;
  winner_id: string | null;
  status?: string;
};

// ─── Rank Helpers ──────────────────────────────────────────────────────────────

const TIER_EMOJI: Record<RankTier, string> = {
  iron: "🔩",
  bronze: "🥉",
  silver: "🥈",
  gold: "🥇",
  platinum: "💎",
  diamond: "👑",
};

const TIER_COLOR: Record<RankTier, string> = {
  iron: "#9CA3AF",
  bronze: "#CD7F32",
  silver: "#C0C0C0",
  gold: "#FFD700",
  platinum: "#5B7FFF",
  diamond: "#A855F7",
};

function RankBadge({ tier, size = "md" }: { tier: RankTier; size?: "sm" | "md" }) {
  const isSmall = size === "sm";
  return (
    <View style={[rb.badge, { borderColor: TIER_COLOR[tier] }, isSmall && rb.badgeSm]}>
      <Text style={[rb.emoji, isSmall && rb.emojiSm]}>{TIER_EMOJI[tier]}</Text>
      <Text style={[rb.label, { color: TIER_COLOR[tier] }, isSmall && rb.labelSm]}>
        {tier.charAt(0).toUpperCase() + tier.slice(1)}
      </Text>
    </View>
  );
}

const rb = StyleSheet.create({
  badge: {
    flexDirection: "row", alignItems: "center", gap: 4,
    borderWidth: 1, borderRadius: 8, paddingHorizontal: 8, paddingVertical: 4,
  },
  badgeSm: { paddingHorizontal: 6, paddingVertical: 2, borderRadius: 6 },
  emoji: { fontSize: 14 },
  emojiSm: { fontSize: 11 },
  label: { fontWeight: "700", fontSize: 12 },
  labelSm: { fontSize: 10 },
});

// ─── League Card ──────────────────────────────────────────────────────────────

function LeagueCard({ league, onPress }: { league: League; onPress: () => void }) {
  const { colors } = useSettings();
  const lc = getStylesLc(colors);
  const tier = league.rank_tier_requirement as RankTier | null;
  return (
    <TouchableOpacity style={lc.card} onPress={onPress}>
      <View style={lc.left}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 8, marginBottom: 4 }}>
          <Text style={lc.name}>{league.name}</Text>
          {tier && <RankBadge tier={tier} size="sm" />}
        </View>
        {league.description ? (
          <Text style={lc.desc} numberOfLines={1}>{league.description}</Text>
        ) : null}
        <Text style={lc.meta}>
          {league.is_rank_league
            ? `🏆 Rank Ligi · ${league.member_count}/${league.max_members} üye`
            : `${league.league_type === "private" ? "🔒 Özel" : "🌐 Açık"} · ${league.member_count}/${league.max_members} üye`}
        </Text>
      </View>
      <Ionicons name="chevron-forward" size={20} color={colors.textMuted} />
    </TouchableOpacity>
  );
}

const getStylesLc = (colors: any) => StyleSheet.create({
  card: {
    flexDirection: "row", alignItems: "center",
    backgroundColor: colors.card, borderRadius: 14, padding: 16, marginBottom: 10,
    borderWidth: 1, borderColor: colors.border,
  },
  left: { flex: 1 },
  name: { color: colors.text, fontWeight: "700", fontSize: 15 },
  desc: { color: colors.textMuted, fontSize: 12, marginBottom: 4 },
  meta: { color: colors.textMuted, fontSize: 11 },
});

// ─── Live Standings Tab (uses WebSocket) ──────────────────────────────────────

function LiveStandings({
  leagueId, members, currentUserId,
}: { leagueId: string; members: Member[]; currentUserId?: string }) {
  const { colors } = useSettings();
  const ls2 = getStylesLs2(colors);
  const { standings, connected, lastEvent } = useLeagueSocket(leagueId);

  // Prefer WS standings if available, else fall back to HTTP members
  const displayMembers: Member[] = standings.length > 0
    ? standings.map((s: any) => ({
        user_id: s.user_id,
        username: s.username,
        points: s.points,
        rank: s.rank,
        wins: s.wins,
        losses: s.losses,
        rank_tier: s.rank_tier,
      }))
    : members;

  return (
    <View style={{ flex: 1 }}>
      <View style={ls2.wsBar}>
        <View style={[ls2.dot, { backgroundColor: connected ? "#22C55E" : "#EF4444" }]} />
        <Text style={ls2.wsLabel}>
          {connected ? "Canlı" : "Bağlanıyor..."}
        </Text>
        {lastEvent && (
          <Text style={ls2.lastEvent} numberOfLines={1}>
            {lastEvent.type === "standing_update"
              ? "Sıralama güncellendi"
              : lastEvent.type === "matchup_resolved"
              ? "Matchup sonuçlandı"
              : lastEvent.type === "rating_update"
              ? "Rating güncellendi"
              : ""}
          </Text>
        )}
      </View>

      <FlatList
        data={displayMembers}
        keyExtractor={(m) => m.user_id}
        renderItem={({ item: m, index }) => {
          const tier = m.rank_tier as RankTier | undefined;
          const isMe = m.user_id === currentUserId;
          return (
            <View style={[ls2.row, isMe && ls2.rowMe]}>
              <Text style={[ls2.rank, isMe && { color: colors.primary }]}>
                #{m.rank ?? index + 1}
              </Text>
              <View style={ls2.info}>
                <Text style={[ls2.name, isMe && { color: colors.primary }]}>
                  {m.username}{isMe ? " (sen)" : ""}
                </Text>
                <Text style={ls2.meta}>{m.wins}G · {m.losses}M</Text>
              </View>
              {tier && <RankBadge tier={tier} size="sm" />}
              <Text style={ls2.pts}>{m.points} puan</Text>
            </View>
          );
        }}
        contentContainerStyle={{ paddingHorizontal: 16 }}
      />
    </View>
  );
}

const getStylesLs2 = (colors: any) => StyleSheet.create({
  wsBar: {
    flexDirection: "row", alignItems: "center", gap: 6,
    paddingHorizontal: 16, paddingVertical: 8,
    backgroundColor: colors.surface, borderBottomWidth: 1, borderBottomColor: colors.border,
  },
  dot: { width: 8, height: 8, borderRadius: 4 },
  wsLabel: { color: colors.textMuted, fontSize: 11, fontWeight: "600" },
  lastEvent: { color: colors.textMuted, fontSize: 11, flex: 1, textAlign: "right" },
  row: {
    flexDirection: "row", alignItems: "center",
    paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: colors.border, gap: 8,
  },
  rowMe: { backgroundColor: colorWithAlpha(colors.primary, 0.06), borderRadius: 8, paddingHorizontal: 4 },
  rank: { color: colors.textMuted, width: 32, fontSize: 14, fontWeight: "700" },
  info: { flex: 1 },
  name: { color: colors.text, fontWeight: "600", fontSize: 14 },
  meta: { color: colors.textMuted, fontSize: 11 },
  pts: { color: colors.primary, fontWeight: "700", fontSize: 14 },
});

// ─── League Detail Modal ───────────────────────────────────────────────────────

function LeagueDetail({ leagueId, onClose }: { leagueId: string; onClose: () => void }) {
  const { user } = useAuth();
  const { colors } = useSettings();
  const ld = getStylesLd(colors);

  const [detail, setDetail] = useState<any>(null);
  const [matchups, setMatchups] = useState<Matchup[]>([]);
  const [vibe, setVibe] = useState<any>(null);
  const [tab, setTab] = useState<"standings" | "matchups">("standings");
  const [loading, setLoading] = useState(true);
  const [joining, setJoining] = useState(false);
  const [joinCode, setJoinCode] = useState("");

  const load = async () => {
    try {
      const [leagueRes, vibeRes] = await Promise.all([
        leaguesApi.get(leagueId),
        vibesApi.current().catch(() => null),
      ]);
      setDetail(leagueRes.data);
      if (vibeRes) {
        setVibe(vibeRes.data);
        const mRes = await leaguesApi.matchups(leagueId, vibeRes.data.id).catch(() => null);
        if (mRes) setMatchups(mRes.data);
      }
    } catch {}
    setLoading(false);
  };

  useFocusEffect(useCallback(() => { load(); }, []));

  const isMember = detail?.members?.some((m: Member) => m.user_id === user?.id);
  const tier = detail?.rank_tier_requirement as RankTier | null;
  const isRankLeague = detail?.is_rank_league;

  const handleJoin = async () => {
    try {
      setJoining(true);
      await leaguesApi.join(leagueId, detail.league_type === "private" ? joinCode : undefined);
      await load();
      Alert.alert("Katıldın!", `${detail.name} ligine hoş geldin!`);
    } catch (err: any) {
      Alert.alert("Hata", err.response?.data?.detail ?? "Katılamadın");
    } finally {
      setJoining(false);
    }
  };

  if (loading) return (
    <View style={ld.center}>
      <ActivityIndicator color={colors.primary} size="large" />
    </View>
  );

  return (
    <View style={ld.container}>
      {/* Header */}
      <View style={ld.header}>
        <TouchableOpacity onPress={onClose} style={{ padding: 4 }}>
          <Ionicons name="arrow-back" size={24} color={colors.text} />
        </TouchableOpacity>
        <View style={{ alignItems: "center", gap: 4 }}>
          <Text style={ld.title}>{detail?.name}</Text>
          {tier && <RankBadge tier={tier} />}
        </View>
        <View style={{ width: 32 }} />
      </View>

      {/* Vibe Banner */}
      {vibe && (
        <View style={ld.vibeBanner}>
          <Text style={ld.vibeLabel}>Bu haftanın vibesi</Text>
          <Text style={ld.vibePrompt}>{vibe.emoji} {vibe.prompt_text}</Text>
          {vibe.hours_remaining != null && (
            <Text style={ld.vibeTime}>{vibe.hours_remaining.toFixed(0)} saat kaldı</Text>
          )}
        </View>
      )}

      {/* Join button — only for non-rank-leagues */}
      {!isMember && !isRankLeague && (
        <View style={ld.joinBox}>
          {detail?.league_type === "private" && (
            <TextInput
              style={ld.codeInput}
              placeholder="Katılım kodunu gir"
              placeholderTextColor={colors.textMuted}
              value={joinCode}
              onChangeText={setJoinCode}
              autoCapitalize="characters"
            />
          )}
          <TouchableOpacity style={ld.joinBtn} onPress={handleJoin} disabled={joining}>
            {joining
              ? <ActivityIndicator color="#fff" />
              : <Text style={ld.joinBtnText}>Lige Katıl</Text>}
          </TouchableOpacity>
        </View>
      )}

      {/* Rank league info banner for non-members */}
      {!isMember && isRankLeague && (
        <View style={ld.rankInfo}>
          <Text style={ld.rankInfoText}>
            Bu lig sadece{" "}
            {tier ? `${TIER_EMOJI[tier]} ${tier.charAt(0).toUpperCase() + tier.slice(1)}` : ""}{" "}
            rankındaki oyuncuları kabul eder. Sezon başında otomatik atanırsın.
          </Text>
        </View>
      )}

      {/* Tabs */}
      <View style={ld.tabs}>
        {(["standings", "matchups"] as const).map((t) => (
          <TouchableOpacity key={t} style={[ld.tab, tab === t && ld.tabActive]} onPress={() => setTab(t)}>
            <Text style={[ld.tabText, tab === t && ld.tabTextActive]}>
              {t === "standings" ? "Sıralama" : "Matchup'lar"}
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      {tab === "standings" ? (
        <LiveStandings
          leagueId={leagueId}
          members={detail?.members ?? []}
          currentUserId={user?.id}
        />
      ) : (
        <FlatList
          data={matchups}
          keyExtractor={(m) => m.id}
          contentContainerStyle={{ paddingHorizontal: 16 }}
          ListEmptyComponent={<Text style={ld.emptyText}>Bu vibe için henüz matchup yok.</Text>}
          renderItem={({ item: m }) => {
            const challengerMember = detail?.members?.find((x: Member) =>
              x.username === m.challenger_username
            );
            return (
              <View style={ld.matchupCard}>
                <Text style={[ld.matchupUser, challengerMember?.user_id === user?.id && { color: colors.primary }]}>
                  {m.challenger_username}
                </Text>
                <Text style={ld.vs}>VS</Text>
                <Text style={[ld.matchupUser, m.status === "resolved" && m.winner_id &&
                  m.winner_id !== challengerMember?.user_id && { color: colors.primary }]}>
                  {m.opponent_username}
                </Text>
                {m.winner_id && (
                  <Text style={ld.winner}>
                    🏆 {m.winner_id === challengerMember?.user_id ? m.challenger_username : m.opponent_username} kazandı
                  </Text>
                )}
                {!m.winner_id && (
                  <Text style={ld.pending}>
                    {m.status === "pending" ? "⏳ Devam ediyor" : "🔄 Devam ediyor"}
                  </Text>
                )}
              </View>
            );
          }}
        />
      )}
    </View>
  );
}

const getStylesLd = (colors: any) => StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  center: { flex: 1, justifyContent: "center", alignItems: "center", backgroundColor: colors.bg },
  header: {
    flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingTop: 52, paddingHorizontal: 16, paddingBottom: 12,
    backgroundColor: colors.surface, borderBottomWidth: 1, borderBottomColor: colors.border,
  },
  title: { color: colors.text, fontWeight: "700", fontSize: 18 },
  vibeBanner: {
    backgroundColor: colorWithAlpha(colors.primary, 0.1), margin: 16, borderRadius: 14, padding: 14,
    borderWidth: 1, borderColor: colors.primary, alignItems: "center",
  },
  vibeLabel: { color: colors.textMuted, fontSize: 11, marginBottom: 4 },
  vibePrompt: { color: colors.primary, fontWeight: "700", fontSize: 18 },
  vibeTime: { color: colors.textMuted, fontSize: 12, marginTop: 4 },
  joinBox: { paddingHorizontal: 16, marginBottom: 8 },
  codeInput: {
    backgroundColor: colors.surface, borderRadius: 10, padding: 12,
    color: colors.text, marginBottom: 8, borderWidth: 1, borderColor: colors.border,
  },
  joinBtn: { backgroundColor: colors.primary, borderRadius: 10, padding: 14, alignItems: "center" },
  joinBtnText: { color: "#fff", fontWeight: "700" },
  rankInfo: {
    margin: 16, backgroundColor: colorWithAlpha(colors.primary, 0.06), borderRadius: 12,
    padding: 12, borderWidth: 1, borderColor: colors.border,
  },
  rankInfoText: { color: colors.textMuted, fontSize: 13, textAlign: "center", lineHeight: 18 },
  tabs: { flexDirection: "row", paddingHorizontal: 16, marginBottom: 0 },
  tab: {
    flex: 1, paddingVertical: 10, alignItems: "center",
    borderBottomWidth: 2, borderBottomColor: "transparent",
  },
  tabActive: { borderBottomColor: colors.primary },
  tabText: { color: colors.textMuted, fontWeight: "600" },
  tabTextActive: { color: colors.primary },
  matchupCard: {
    backgroundColor: colors.card, borderRadius: 14, padding: 16,
    marginBottom: 10, alignItems: "center",
    borderWidth: 1, borderColor: colors.border,
  },
  matchupUser: { color: colors.text, fontWeight: "700", fontSize: 15 },
  vs: { color: colors.textMuted, fontSize: 12, marginVertical: 4 },
  winner: { color: "#F59E0B", marginTop: 6, fontWeight: "700", fontSize: 13 },
  pending: { color: colors.textMuted, marginTop: 6, fontSize: 12 },
  emptyText: { color: colors.textMuted, textAlign: "center", marginTop: 40 },
});

// ─── Main Screen ──────────────────────────────────────────────────────────────

export default function LeaguesScreen() {
  const { user } = useAuth();
  const { colors } = useSettings();
  const ls = getStylesLs(colors);

  const [leagues, setLeagues] = useState<League[]>([]);
  const [myLeagues, setMyLeagues] = useState<League[]>([]);
  const [rankLeagues, setRankLeagues] = useState<League[]>([]);
  const [tab, setTab] = useState<"mine" | "rank" | "discover">("mine");
  const [search, setSearch] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [selectedLeagueId, setSelectedLeagueId] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [joiningRank, setJoiningRank] = useState(false);

  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newType, setNewType] = useState<"public" | "private">("public");
  const [creating, setCreating] = useState(false);

  const load = async () => {
    const [pub, mine] = await Promise.all([
      leaguesApi.list({ search: search || undefined }).catch(() => ({ data: [] })),
      leaguesApi.list({ my_leagues: true }).catch(() => ({ data: [] })),
    ]);
    const allPub: League[] = pub.data;
    const allMine: League[] = mine.data;

    setLeagues(allPub.filter((l) => !l.is_rank_league));
    setMyLeagues(allMine.filter((l) => !l.is_rank_league));
    setRankLeagues(allPub.filter((l) => l.is_rank_league));
  };

  useFocusEffect(useCallback(() => { load(); }, []));

  const refresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  const createLeague = async () => {
    if (!newName.trim()) return Alert.alert("Lig adı gir");
    try {
      setCreating(true);
      await leaguesApi.create({ name: newName.trim(), description: newDesc || undefined, league_type: newType });
      setShowCreate(false);
      setNewName(""); setNewDesc(""); setNewType("public");
      await load();
    } catch (err: any) {
      Alert.alert("Hata", err.response?.data?.detail ?? "Lig oluşturulamadı");
    } finally {
      setCreating(false);
    }
  };

  // Join user's own rank league (find matching tier)
  const joinMyRankLeague = async () => {
    if (!user?.rank_tier) return;
    const myLeague = rankLeagues.find((l) => l.rank_tier_requirement === user.rank_tier);
    if (!myLeague) {
      Alert.alert("Lig Bulunamadı", "Kendi rank'ındaki lig henüz oluşturulmamış.");
      return;
    }
    try {
      setJoiningRank(true);
      await leaguesApi.join(myLeague.id);
      await load();
      Alert.alert("Katıldın!", `${myLeague.name} ligine hoş geldin! 🎉`);
    } catch (err: any) {
      Alert.alert("Hata", err.response?.data?.detail ?? "Katılamadın");
    } finally {
      setJoiningRank(false);
    }
  };

  if (selectedLeagueId) {
    return <LeagueDetail leagueId={selectedLeagueId} onClose={() => setSelectedLeagueId(null)} />;
  }

  const userTier = user?.rank_tier as RankTier | undefined;
  const isInRankLeague = myLeagues.some((l) =>
    (l as any).is_rank_league && (l as any).rank_tier_requirement === userTier
  ) || rankLeagues.some((l) =>
    l.rank_tier_requirement === userTier &&
    (l as any).is_member
  );

  let displayed: League[] = [];
  if (tab === "mine") displayed = myLeagues;
  else if (tab === "rank") displayed = rankLeagues;
  else displayed = leagues;

  return (
    <View style={ls.container}>
      {/* Header */}
      <View style={ls.header}>
        <Text style={ls.title}>Ligler</Text>
        <TouchableOpacity onPress={() => setShowCreate(true)} style={ls.createBtn}>
          <Ionicons name="add" size={22} color={colors.primary} />
        </TouchableOpacity>
      </View>

      {/* Rank League Join Banner */}
      {userTier && !isInRankLeague && (
        <TouchableOpacity
          style={[ls.rankBanner, { borderColor: TIER_COLOR[userTier] }]}
          onPress={joinMyRankLeague}
          disabled={joiningRank}
        >
          <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
            <Text style={ls.rankBannerEmoji}>{TIER_EMOJI[userTier]}</Text>
            <View>
              <Text style={[ls.rankBannerTitle, { color: TIER_COLOR[userTier] }]}>
                Rank Ligine Katıl
              </Text>
              <Text style={ls.rankBannerSub}>
                {userTier.charAt(0).toUpperCase() + userTier.slice(1)} Ligi · Bu haftaki maçlara gir
              </Text>
            </View>
            {joiningRank
              ? <ActivityIndicator color={TIER_COLOR[userTier]} style={{ marginLeft: "auto" }} />
              : <Ionicons name="arrow-forward" size={18} color={TIER_COLOR[userTier]} style={{ marginLeft: "auto" }} />
            }
          </View>
        </TouchableOpacity>
      )}

      {/* Tabs */}
      <View style={ls.tabs}>
        {([
          { key: "mine", label: "Liglerim" },
          { key: "rank", label: "Rank Ligleri" },
          { key: "discover", label: "Keşfet" },
        ] as const).map(({ key, label }) => (
          <TouchableOpacity key={key} style={[ls.tab, tab === key && ls.tabActive]} onPress={() => setTab(key)}>
            <Text style={[ls.tabText, tab === key && ls.tabTextActive]}>{label}</Text>
          </TouchableOpacity>
        ))}
      </View>

      {tab === "discover" && (
        <TextInput
          style={ls.search}
          placeholder="Lig ara..."
          placeholderTextColor={colors.textMuted}
          value={search}
          onChangeText={setSearch}
          onSubmitEditing={load}
          returnKeyType="search"
        />
      )}

      <FlatList
        data={displayed}
        keyExtractor={(l) => l.id}
        renderItem={({ item }) => (
          <LeagueCard league={item} onPress={() => setSelectedLeagueId(item.id)} />
        )}
        contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 20, paddingTop: 8 }}
        ListEmptyComponent={
          <Text style={ls.empty}>
            {tab === "mine"
              ? "Henüz hiçbir lige katılmadın."
              : tab === "rank"
              ? "Aktif rank ligi bulunamadı."
              : "Açık lig bulunamadı."}
          </Text>
        }
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={colors.primary} />}
      />

      {/* Create League Modal */}
      <Modal visible={showCreate} animationType="slide" presentationStyle="pageSheet">
        <View style={ls.modal}>
          <View style={ls.modalHeader}>
            <TouchableOpacity onPress={() => setShowCreate(false)}>
              <Text style={{ color: colors.textMuted }}>İptal</Text>
            </TouchableOpacity>
            <Text style={ls.modalTitle}>Yeni Lig</Text>
            <TouchableOpacity onPress={createLeague} disabled={creating}>
              {creating
                ? <ActivityIndicator color={colors.primary} />
                : <Text style={{ color: colors.primary, fontWeight: "700" }}>Oluştur</Text>}
            </TouchableOpacity>
          </View>
          <ScrollView style={{ padding: 20 }}>
            <Text style={ls.label}>Lig Adı *</Text>
            <TextInput
              style={ls.input} value={newName} onChangeText={setNewName}
              placeholder="ör. Streetwear Koyu" placeholderTextColor={colors.textMuted}
            />
            <Text style={ls.label}>Açıklama</Text>
            <TextInput
              style={[ls.input, { height: 80, textAlignVertical: "top" }]}
              value={newDesc} onChangeText={setNewDesc}
              placeholder="İsteğe bağlı açıklama" placeholderTextColor={colors.textMuted}
              multiline
            />
            <Text style={ls.label}>Tür</Text>
            <View style={{ flexDirection: "row", gap: 10 }}>
              {(["public", "private"] as const).map((t) => (
                <TouchableOpacity
                  key={t}
                  style={[ls.typeBtn, newType === t && ls.typeBtnActive]}
                  onPress={() => setNewType(t)}
                >
                  <Text style={[ls.typeBtnText, newType === t && { color: colors.primary }]}>
                    {t === "public" ? "🌐 Açık" : "🔒 Özel"}
                  </Text>
                </TouchableOpacity>
              ))}
            </View>
            {newType === "private" && (
              <Text style={ls.hint}>Katılım kodu otomatik oluşturulur — arkadaşlarınla paylaş.</Text>
            )}
          </ScrollView>
        </View>
      </Modal>
    </View>
  );
}

const getStylesLs = (colors: any) => StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  header: {
    flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingTop: 52, paddingHorizontal: 16, paddingBottom: 12,
    backgroundColor: colors.surface, borderBottomWidth: 1, borderBottomColor: colors.border,
  },
  title: { color: colors.text, fontWeight: "800", fontSize: 22 },
  createBtn: { padding: 4 },
  rankBanner: {
    margin: 16, marginBottom: 4, backgroundColor: colorWithAlpha(colors.primary, 0.06),
    borderRadius: 14, padding: 14, borderWidth: 1.5,
  },
  rankBannerEmoji: { fontSize: 28 },
  rankBannerTitle: { fontWeight: "700", fontSize: 15 },
  rankBannerSub: { color: colors.textMuted, fontSize: 12, marginTop: 2 },
  tabs: { flexDirection: "row", paddingHorizontal: 16, paddingTop: 8 },
  tab: {
    flex: 1, paddingVertical: 8, alignItems: "center",
    borderBottomWidth: 2, borderBottomColor: "transparent",
  },
  tabActive: { borderBottomColor: colors.primary },
  tabText: { color: colors.textMuted, fontWeight: "600", fontSize: 12 },
  tabTextActive: { color: colors.primary },
  search: {
    margin: 16, backgroundColor: colors.surface, borderRadius: 12,
    padding: 12, color: colors.text, borderWidth: 1, borderColor: colors.border,
  },
  empty: { color: colors.textMuted, textAlign: "center", marginTop: 60, fontSize: 14 },
  modal: { flex: 1, backgroundColor: colors.bg },
  modalHeader: {
    flexDirection: "row", justifyContent: "space-between", alignItems: "center",
    padding: 16, paddingTop: 20, borderBottomWidth: 1, borderBottomColor: colors.border,
  },
  modalTitle: { color: colors.text, fontWeight: "700", fontSize: 16 },
  label: { color: colors.textMuted, fontSize: 12, marginBottom: 6, marginTop: 14, fontWeight: "600" },
  input: {
    backgroundColor: colors.surface, borderRadius: 12, padding: 14,
    color: colors.text, borderWidth: 1, borderColor: colors.border,
  },
  typeBtn: {
    flex: 1, padding: 12, borderRadius: 10,
    borderWidth: 1, borderColor: colors.border, alignItems: "center",
  },
  typeBtnActive: { borderColor: colors.primary, backgroundColor: colorWithAlpha(colors.primary, 0.1) },
  typeBtnText: { color: colors.textMuted, fontWeight: "600" },
  hint: { color: colors.textMuted, fontSize: 12, marginTop: 8 },
});
