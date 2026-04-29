import React, { useCallback, useState } from "react";
import {
  View, Text, FlatList, StyleSheet, TouchableOpacity, TextInput,
  Modal, Alert, ActivityIndicator, ScrollView, RefreshControl,
} from "react-native";
import { leaguesApi, vibesApi } from "../../src/services/api";
import { COLORS } from "../../src/constants/config";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect } from "expo-router";
import { useAuth } from "../../src/context/AuthContext";

type League = {
  id: string;
  name: string;
  description: string | null;
  league_type: string;
  join_code: string | null;
  max_members: number;
  member_count: number;
};

type Member = {
  user_id: string;
  username: string;
  points: number;
  rank: number | null;
  wins: number;
  losses: number;
};

type Matchup = {
  id: string;
  challenger_username: string;
  opponent_username: string;
  winner_id: string | null;
};

function LeagueCard({ league, onPress }: { league: League; onPress: () => void }) {
  return (
    <TouchableOpacity style={lc.card} onPress={onPress}>
      <View style={lc.left}>
        <Text style={lc.name}>{league.name}</Text>
        {league.description ? <Text style={lc.desc} numberOfLines={1}>{league.description}</Text> : null}
        <Text style={lc.meta}>
          {league.league_type === "private" ? "🔒 Private" : "🌐 Public"} · {league.member_count}/{league.max_members} members
        </Text>
      </View>
      <Ionicons name="chevron-forward" size={20} color={COLORS.textMuted} />
    </TouchableOpacity>
  );
}

const lc = StyleSheet.create({
  card: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: COLORS.card,
    borderRadius: 14,
    padding: 16,
    marginBottom: 10,
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  left: { flex: 1 },
  name: { color: COLORS.text, fontWeight: "700", fontSize: 15, marginBottom: 2 },
  desc: { color: COLORS.textMuted, fontSize: 12, marginBottom: 4 },
  meta: { color: COLORS.textMuted, fontSize: 11 },
});

function LeagueDetail({ leagueId, onClose }: { leagueId: string; onClose: () => void }) {
  const { user } = useAuth();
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

  const handleJoin = async () => {
    try {
      setJoining(true);
      await leaguesApi.join(leagueId, detail.league_type === "private" ? joinCode : undefined);
      await load();
      Alert.alert("Joined!", `You're now in ${detail.name}`);
    } catch (err: any) {
      Alert.alert("Error", err.response?.data?.detail ?? "Could not join");
    } finally {
      setJoining(false);
    }
  };

  if (loading) return (
    <View style={ld.center}>
      <ActivityIndicator color={COLORS.primary} size="large" />
    </View>
  );

  return (
    <View style={ld.container}>
      <View style={ld.header}>
        <TouchableOpacity onPress={onClose} style={{ padding: 4 }}>
          <Ionicons name="arrow-back" size={24} color={COLORS.text} />
        </TouchableOpacity>
        <Text style={ld.title}>{detail?.name}</Text>
        <View style={{ width: 32 }} />
      </View>

      {vibe && (
        <View style={ld.vibeBanner}>
          <Text style={ld.vibeLabel}>This week's vibe</Text>
          <Text style={ld.vibePrompt}>{vibe.emoji} {vibe.prompt_text}</Text>
          {vibe.hours_remaining !== null && (
            <Text style={ld.vibeTime}>{vibe.hours_remaining.toFixed(0)}h remaining</Text>
          )}
        </View>
      )}

      {!isMember && (
        <View style={ld.joinBox}>
          {detail?.league_type === "private" && (
            <TextInput
              style={ld.codeInput}
              placeholder="Enter join code"
              placeholderTextColor={COLORS.textMuted}
              value={joinCode}
              onChangeText={setJoinCode}
              autoCapitalize="characters"
            />
          )}
          <TouchableOpacity style={ld.joinBtn} onPress={handleJoin} disabled={joining}>
            {joining ? <ActivityIndicator color="#fff" /> : <Text style={ld.joinBtnText}>Join League</Text>}
          </TouchableOpacity>
        </View>
      )}

      <View style={ld.tabs}>
        {(["standings", "matchups"] as const).map((t) => (
          <TouchableOpacity key={t} style={[ld.tab, tab === t && ld.tabActive]} onPress={() => setTab(t)}>
            <Text style={[ld.tabText, tab === t && ld.tabTextActive]}>
              {t.charAt(0).toUpperCase() + t.slice(1)}
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      {tab === "standings" ? (
        <FlatList
          data={detail?.members ?? []}
          keyExtractor={(m) => m.user_id}
          renderItem={({ item: m, index }) => (
            <View style={ld.memberRow}>
              <Text style={ld.rank}>#{m.rank ?? index + 1}</Text>
              <View style={ld.memberInfo}>
                <Text style={[ld.memberName, m.user_id === user?.id && { color: COLORS.primary }]}>
                  {m.username} {m.user_id === user?.id ? "(you)" : ""}
                </Text>
                <Text style={ld.memberMeta}>{m.wins}W · {m.losses}L</Text>
              </View>
              <Text style={ld.memberPoints}>{m.points} pts</Text>
            </View>
          )}
          contentContainerStyle={{ paddingHorizontal: 16 }}
        />
      ) : (
        <FlatList
          data={matchups}
          keyExtractor={(m) => m.id}
          contentContainerStyle={{ paddingHorizontal: 16 }}
          ListEmptyComponent={<Text style={ld.emptyText}>No matchups yet for this vibe.</Text>}
          renderItem={({ item: m }) => (
            <View style={ld.matchupCard}>
              <Text style={ld.matchupUser}>{m.challenger_username}</Text>
              <Text style={ld.vs}>VS</Text>
              <Text style={ld.matchupUser}>{m.opponent_username}</Text>
              {m.winner_id && (
                <Text style={ld.winner}>
                  🏆 {m.challenger_username === m.opponent_username ? "Draw" :
                    m.winner_id === detail?.members?.find((x: Member) => x.username === m.challenger_username)?.user_id
                      ? m.challenger_username : m.opponent_username}
                </Text>
              )}
            </View>
          )}
        />
      )}
    </View>
  );
}

const ld = StyleSheet.create({
  container: { flex: 1, backgroundColor: COLORS.bg },
  center: { flex: 1, justifyContent: "center", alignItems: "center", backgroundColor: COLORS.bg },
  header: {
    flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingTop: 52, paddingHorizontal: 16, paddingBottom: 12,
    backgroundColor: COLORS.surface, borderBottomWidth: 1, borderBottomColor: COLORS.border,
  },
  title: { color: COLORS.text, fontWeight: "700", fontSize: 18 },
  vibeBanner: {
    backgroundColor: "rgba(168,85,247,0.1)",
    margin: 16, borderRadius: 14, padding: 14,
    borderWidth: 1, borderColor: COLORS.primary,
    alignItems: "center",
  },
  vibeLabel: { color: COLORS.textMuted, fontSize: 11, marginBottom: 4 },
  vibePrompt: { color: COLORS.primary, fontWeight: "700", fontSize: 18 },
  vibeTime: { color: COLORS.textMuted, fontSize: 12, marginTop: 4 },
  joinBox: { paddingHorizontal: 16, marginBottom: 8 },
  codeInput: {
    backgroundColor: COLORS.surface, borderRadius: 10, padding: 12,
    color: COLORS.text, marginBottom: 8, borderWidth: 1, borderColor: COLORS.border,
  },
  joinBtn: { backgroundColor: COLORS.primary, borderRadius: 10, padding: 14, alignItems: "center" },
  joinBtnText: { color: "#fff", fontWeight: "700" },
  tabs: { flexDirection: "row", paddingHorizontal: 16, marginBottom: 8 },
  tab: { flex: 1, paddingVertical: 10, alignItems: "center", borderBottomWidth: 2, borderBottomColor: "transparent" },
  tabActive: { borderBottomColor: COLORS.primary },
  tabText: { color: COLORS.textMuted, fontWeight: "600" },
  tabTextActive: { color: COLORS.primary },
  memberRow: {
    flexDirection: "row", alignItems: "center",
    paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: COLORS.border,
  },
  rank: { color: COLORS.textMuted, width: 36, fontSize: 14, fontWeight: "700" },
  memberInfo: { flex: 1 },
  memberName: { color: COLORS.text, fontWeight: "600", fontSize: 14 },
  memberMeta: { color: COLORS.textMuted, fontSize: 11 },
  memberPoints: { color: COLORS.primary, fontWeight: "700", fontSize: 15 },
  matchupCard: {
    backgroundColor: COLORS.card, borderRadius: 14, padding: 16,
    marginBottom: 10, alignItems: "center",
    borderWidth: 1, borderColor: COLORS.border,
  },
  matchupUser: { color: COLORS.text, fontWeight: "700", fontSize: 15 },
  vs: { color: COLORS.textMuted, fontSize: 12, marginVertical: 4 },
  winner: { color: COLORS.star, marginTop: 6, fontWeight: "600" },
  emptyText: { color: COLORS.textMuted, textAlign: "center", marginTop: 40 },
});

export default function LeaguesScreen() {
  const [leagues, setLeagues] = useState<League[]>([]);
  const [myLeagues, setMyLeagues] = useState<League[]>([]);
  const [tab, setTab] = useState<"discover" | "mine">("mine");
  const [search, setSearch] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [selectedLeagueId, setSelectedLeagueId] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newType, setNewType] = useState<"public" | "private">("public");
  const [creating, setCreating] = useState(false);

  const load = async () => {
    const [pub, mine] = await Promise.all([
      leaguesApi.list({ search: search || undefined }).catch(() => ({ data: [] })),
      leaguesApi.list({ my_leagues: true }).catch(() => ({ data: [] })),
    ]);
    setLeagues(pub.data);
    setMyLeagues(mine.data);
  };

  useFocusEffect(useCallback(() => { load(); }, []));

  const refresh = async () => { setRefreshing(true); await load(); setRefreshing(false); };

  const createLeague = async () => {
    if (!newName.trim()) return Alert.alert("Enter a league name");
    try {
      setCreating(true);
      await leaguesApi.create({ name: newName.trim(), description: newDesc || undefined, league_type: newType });
      setShowCreate(false);
      setNewName(""); setNewDesc(""); setNewType("public");
      await load();
    } catch (err: any) {
      Alert.alert("Error", err.response?.data?.detail ?? "Could not create league");
    } finally {
      setCreating(false);
    }
  };

  if (selectedLeagueId) {
    return <LeagueDetail leagueId={selectedLeagueId} onClose={() => setSelectedLeagueId(null)} />;
  }

  const displayed = tab === "mine" ? myLeagues : leagues;

  return (
    <View style={ls.container}>
      <View style={ls.header}>
        <Text style={ls.title}>Leagues</Text>
        <TouchableOpacity onPress={() => setShowCreate(true)} style={ls.createBtn}>
          <Ionicons name="add" size={22} color={COLORS.primary} />
        </TouchableOpacity>
      </View>

      <View style={ls.tabs}>
        {(["mine", "discover"] as const).map((t) => (
          <TouchableOpacity key={t} style={[ls.tab, tab === t && ls.tabActive]} onPress={() => setTab(t)}>
            <Text style={[ls.tabText, tab === t && ls.tabTextActive]}>
              {t === "mine" ? "My Leagues" : "Discover"}
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      {tab === "discover" && (
        <TextInput
          style={ls.search}
          placeholder="Search leagues..."
          placeholderTextColor={COLORS.textMuted}
          value={search}
          onChangeText={(v) => { setSearch(v); }}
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
        contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 20 }}
        ListEmptyComponent={
          <Text style={ls.empty}>
            {tab === "mine" ? "You haven't joined any leagues yet." : "No public leagues found."}
          </Text>
        }
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={COLORS.primary} />}
      />

      <Modal visible={showCreate} animationType="slide" presentationStyle="pageSheet">
        <View style={ls.modal}>
          <View style={ls.modalHeader}>
            <TouchableOpacity onPress={() => setShowCreate(false)}>
              <Text style={{ color: COLORS.textMuted }}>Cancel</Text>
            </TouchableOpacity>
            <Text style={ls.modalTitle}>New League</Text>
            <TouchableOpacity onPress={createLeague} disabled={creating}>
              {creating ? <ActivityIndicator color={COLORS.primary} /> : <Text style={{ color: COLORS.primary, fontWeight: "700" }}>Create</Text>}
            </TouchableOpacity>
          </View>
          <ScrollView style={{ padding: 20 }}>
            <Text style={ls.label}>League Name *</Text>
            <TextInput style={ls.input} value={newName} onChangeText={setNewName} placeholder="e.g. Street Style Kings" placeholderTextColor={COLORS.textMuted} />
            <Text style={ls.label}>Description</Text>
            <TextInput style={[ls.input, { height: 80, textAlignVertical: "top" }]} value={newDesc} onChangeText={setNewDesc} placeholder="Optional description" placeholderTextColor={COLORS.textMuted} multiline />
            <Text style={ls.label}>Type</Text>
            <View style={{ flexDirection: "row", gap: 10 }}>
              {(["public", "private"] as const).map((t) => (
                <TouchableOpacity
                  key={t}
                  style={[ls.typeBtn, newType === t && ls.typeBtnActive]}
                  onPress={() => setNewType(t)}
                >
                  <Text style={[ls.typeBtnText, newType === t && { color: COLORS.primary }]}>
                    {t === "public" ? "🌐 Public" : "🔒 Private"}
                  </Text>
                </TouchableOpacity>
              ))}
            </View>
            {newType === "private" && (
              <Text style={ls.hint}>A join code will be generated automatically — share it with friends.</Text>
            )}
          </ScrollView>
        </View>
      </Modal>
    </View>
  );
}

const ls = StyleSheet.create({
  container: { flex: 1, backgroundColor: COLORS.bg },
  header: {
    flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingTop: 52, paddingHorizontal: 16, paddingBottom: 12,
    backgroundColor: COLORS.surface, borderBottomWidth: 1, borderBottomColor: COLORS.border,
  },
  title: { color: COLORS.text, fontWeight: "800", fontSize: 22 },
  createBtn: { padding: 4 },
  tabs: { flexDirection: "row", paddingHorizontal: 16, paddingTop: 12 },
  tab: { flex: 1, paddingVertical: 8, alignItems: "center", borderBottomWidth: 2, borderBottomColor: "transparent" },
  tabActive: { borderBottomColor: COLORS.primary },
  tabText: { color: COLORS.textMuted, fontWeight: "600" },
  tabTextActive: { color: COLORS.primary },
  search: {
    margin: 16, backgroundColor: COLORS.surface, borderRadius: 12,
    padding: 12, color: COLORS.text, borderWidth: 1, borderColor: COLORS.border,
  },
  empty: { color: COLORS.textMuted, textAlign: "center", marginTop: 60, fontSize: 14 },
  modal: { flex: 1, backgroundColor: COLORS.bg },
  modalHeader: {
    flexDirection: "row", justifyContent: "space-between", alignItems: "center",
    padding: 16, paddingTop: 20, borderBottomWidth: 1, borderBottomColor: COLORS.border,
  },
  modalTitle: { color: COLORS.text, fontWeight: "700", fontSize: 16 },
  label: { color: COLORS.textMuted, fontSize: 12, marginBottom: 6, marginTop: 14, fontWeight: "600" },
  input: {
    backgroundColor: COLORS.surface, borderRadius: 12, padding: 14,
    color: COLORS.text, borderWidth: 1, borderColor: COLORS.border,
  },
  typeBtn: {
    flex: 1, padding: 12, borderRadius: 10,
    borderWidth: 1, borderColor: COLORS.border, alignItems: "center",
  },
  typeBtnActive: { borderColor: COLORS.primary, backgroundColor: "rgba(168,85,247,0.1)" },
  typeBtnText: { color: COLORS.textMuted, fontWeight: "600" },
  hint: { color: COLORS.textMuted, fontSize: 12, marginTop: 8 },
});
