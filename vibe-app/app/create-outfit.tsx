import React, { useCallback, useEffect, useState } from "react";
import {
  View, Text, StyleSheet, TouchableOpacity, Image, ScrollView,
  ActivityIndicator, Alert, TextInput,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { useRouter } from "expo-router";
import { wardrobeApi } from "../src/services/api";
import { normalizeMediaUrl } from "../src/constants/config";
import { useSettings } from "../src/context/SettingsContext";

type Item = { id: string; label: string; name: string; image_url: string; thumbnail_url?: string };

// Human taxonomy. `cat` is the representative label the backend normalizes.
const SLOTS = [
  { key: "top", title: "Üst", cat: "top", labels: ["top"] },
  { key: "bottom", title: "Alt", cat: "pants", labels: ["pants", "skirt", "shorts"] },
  { key: "dress", title: "Tek Parça", cat: "dress", labels: ["dress"] },
  { key: "outerwear", title: "Dış Giyim", cat: "jacket", labels: ["jacket", "coat"] },
  { key: "shoes", title: "Ayakkabı", cat: "feet", labels: ["feet"] },
  { key: "bag", title: "Çanta", cat: "bag", labels: ["bag"] },
  { key: "accessory", title: "Aksesuar", cat: "hat", labels: ["hat", "glasses", "scarf", "jewelry", "belt"] },
] as const;

type SlotKey = (typeof SLOTS)[number]["key"];

export default function CreateOutfitScreen() {
  const router = useRouter();
  const { colors } = useSettings();
  const s = getStyles(colors);

  const [items, setItems] = useState<Item[]>([]);
  const [selected, setSelected] = useState<Record<string, Item | null>>({});
  const [openSlot, setOpenSlot] = useState<SlotKey | null>(null);
  const [busySlot, setBusySlot] = useState<SlotKey | null>(null);
  const [score, setScore] = useState<number | null>(null);
  const [scoring, setScoring] = useState(false);
  const [saving, setSaving] = useState(false);
  const [name, setName] = useState("");
  const [polySuggest, setPolySuggest] = useState<Record<string, any[]>>({});

  const thumb = (u?: string | null) => (u ? normalizeMediaUrl(u) ?? u : undefined);

  useEffect(() => {
    wardrobeApi.list().then(({ data }) => setItems(data.items)).catch(() => {});
  }, []);

  const chosen = SLOTS.map((sl) => selected[sl.key]).filter(Boolean) as Item[];
  const itemsForSlot = (sl: typeof SLOTS[number]) => items.filter((i) => (sl.labels as readonly string[]).includes(i.label));

  const pick = (slot: SlotKey, item: Item | null) => {
    setSelected((p) => ({ ...p, [slot]: item }));
    setOpenSlot(null);
    setScore(null);
  };

  // FITB: let the model fill this slot from the wardrobe (seed = other chosen items).
  const autoFill = async (sl: typeof SLOTS[number]) => {
    const seed = chosen.filter((c) => c.id !== selected[sl.key]?.id).map((c) => c.id);
    if (!seed.length) { Alert.alert("Önce bir parça ekle", "Modelin tamamlaması için kombine en az bir parça koy."); return; }
    setBusySlot(sl.key);
    try {
      const { data } = await wardrobeApi.fillSlot(sl.cat, seed, "wardrobe", 1);
      const best = (data.suggestions ?? [])[0];
      if (best?.id) {
        const it = items.find((i) => i.id === best.id) ?? best;
        pick(sl.key, it);
      } else Alert.alert("Öneri yok", "Dolabında bu kategoride uygun parça bulunamadı.");
    } catch { Alert.alert("Hata", "Model şu an çalışmıyor olabilir."); }
    setBusySlot(null);
  };

  // CIR: catalog suggestions for this slot from Polyvore.
  const polyFill = async (sl: typeof SLOTS[number]) => {
    const seed = chosen.map((c) => c.id);
    if (!seed.length) { Alert.alert("Önce bir parça ekle", "Polyvore önerisi için kombine en az bir parça koy."); return; }
    setBusySlot(sl.key);
    try {
      const { data } = await wardrobeApi.fillSlot(sl.cat, seed, "polyvore", 6);
      setPolySuggest((p) => ({ ...p, [sl.key]: data.suggestions ?? [] }));
      setOpenSlot(sl.key);
    } catch { Alert.alert("Hata", "Polyvore önerisi alınamadı."); }
    setBusySlot(null);
  };

  const getScore = async () => {
    if (chosen.length < 2) { Alert.alert("En az 2 parça", "Uyum skoru için kombinde en az 2 parça olmalı."); return; }
    setScoring(true);
    try {
      const { data } = await wardrobeApi.scoreOutfit(chosen.map((c) => c.id));
      setScore(data.score ?? null);
    } catch { Alert.alert("Hata", "Skor alınamadı."); }
    setScoring(false);
  };

  const save = async () => {
    if (chosen.length < 2) { Alert.alert("En az 2 parça", "Kaydetmek için kombinde en az 2 parça olmalı."); return; }
    setSaving(true);
    try {
      await wardrobeApi.saveOutfit(chosen.map((c) => c.id), name || undefined);
      Alert.alert("Kaydedildi ✨", "Kombinin kaydedildi.", [{ text: "Tamam", onPress: () => router.back() }]);
    } catch { Alert.alert("Hata", "Kombin kaydedilemedi."); }
    setSaving(false);
  };

  const scorePct = score != null ? Math.round(score * 100) : null;
  const scoreColor = scorePct == null ? colors.textMuted : scorePct >= 66 ? "#22c55e" : scorePct >= 33 ? "#f59e0b" : "#ef4444";

  return (
    <View style={s.container}>
      <View style={s.header}>
        <TouchableOpacity onPress={() => router.back()} hitSlop={12}><Ionicons name="chevron-back" size={26} color={colors.text} /></TouchableOpacity>
        <Text style={s.title}>Kombin Oluştur</Text>
        <View style={{ width: 26 }} />
      </View>

      <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 140 }}>
        {SLOTS.map((sl) => {
          const sel = selected[sl.key];
          const opts = itemsForSlot(sl);
          const polys = polySuggest[sl.key] ?? [];
          return (
            <View key={sl.key} style={s.slot}>
              <View style={s.slotHead}>
                <Text style={s.slotTitle}>{sl.title}</Text>
                <View style={{ flexDirection: "row", gap: 8 }}>
                  <TouchableOpacity style={s.miniBtn} onPress={() => autoFill(sl)} disabled={busySlot === sl.key}>
                    {busySlot === sl.key ? <ActivityIndicator size="small" color={colors.primary} /> :
                      <><Ionicons name="sparkles" size={12} color={colors.primary} /><Text style={s.miniBtnText}>Dolaptan AI</Text></>}
                  </TouchableOpacity>
                  <TouchableOpacity style={s.miniBtn} onPress={() => polyFill(sl)} disabled={busySlot === sl.key}>
                    <Ionicons name="search" size={12} color="#38bdf8" /><Text style={[s.miniBtnText, { color: "#38bdf8" }]}>Katalog AI</Text>
                  </TouchableOpacity>
                </View>
              </View>

              {/* Selected item or empty */}
              <TouchableOpacity style={s.slotBox} onPress={() => setOpenSlot(openSlot === sl.key ? null : sl.key)}>
                {sel ? (
                  <>
                    <Image source={{ uri: thumb(sel.thumbnail_url || sel.image_url) }} style={s.slotImg} />
                    <Text style={s.slotItemName} numberOfLines={1}>{sel.name || sel.label}</Text>
                    <TouchableOpacity onPress={() => pick(sl.key, null)} style={s.removeBtn}><Ionicons name="close" size={16} color={colors.textMuted} /></TouchableOpacity>
                  </>
                ) : (
                  <View style={s.slotEmpty}><Ionicons name="add" size={22} color={colors.textMuted} /><Text style={s.slotEmptyText}>Parça seç</Text></View>
                )}
              </TouchableOpacity>

              {/* Inline picker */}
              {openSlot === sl.key && (
                <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginTop: 8 }}>
                  {opts.length === 0 && polys.length === 0 && <Text style={s.muted}>Bu kategoride parça yok.</Text>}
                  {opts.map((it) => (
                    <TouchableOpacity key={it.id} style={s.pickCard} onPress={() => pick(sl.key, it)}>
                      <Image source={{ uri: thumb(it.thumbnail_url || it.image_url) }} style={s.pickImg} />
                    </TouchableOpacity>
                  ))}
                  {polys.map((p, i) => (
                    <TouchableOpacity
                      key={`p${i}`}
                      style={[s.pickCard, { borderColor: "#38bdf8" }]}
                      onPress={() => Alert.alert("Katalog önerisi", "Bu parça Polyvore kataloğundan geldi; gardırobuna eklenmediği için kombine kaydedilmez.")}
                    >
                      <Image source={{ uri: thumb(p.image_url) }} style={s.pickImg} />
                      <Text style={s.polyBadge}>Katalog</Text>
                      <Text style={s.polyScore}>{Math.round((p.score ?? 0) * 100)}%</Text>
                    </TouchableOpacity>
                  ))}
                </ScrollView>
              )}
            </View>
          );
        })}
      </ScrollView>

      {/* Bottom action bar */}
      <View style={s.bottom}>
        <View style={s.scoreRow}>
          <TextInput style={s.nameInput} placeholder="Kombine isim ver (opsiyonel)" placeholderTextColor={colors.textMuted} value={name} onChangeText={setName} maxLength={60} />
          {scorePct != null && <View style={[s.scorePill, { borderColor: scoreColor }]}><Text style={[s.scorePillText, { color: scoreColor }]}>Uyum {scorePct}%</Text></View>}
        </View>
        <View style={s.btnRow}>
          <TouchableOpacity style={[s.actBtn, s.scoreBtn]} onPress={getScore} disabled={scoring}>
            {scoring ? <ActivityIndicator color={colors.primary} /> : <><Ionicons name="analytics" size={18} color={colors.primary} /><Text style={[s.actText, { color: colors.primary }]}>Uyum Skoru</Text></>}
          </TouchableOpacity>
          <TouchableOpacity style={[s.actBtn, s.saveBtn]} onPress={save} disabled={saving}>
            {saving ? <ActivityIndicator color="#fff" /> : <><Ionicons name="bookmark" size={18} color="#fff" /><Text style={[s.actText, { color: "#fff" }]}>Kaydet</Text></>}
          </TouchableOpacity>
        </View>
      </View>
    </View>
  );
}

function getStyles(colors: any) {
  return StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.bg },
    header: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingTop: 52, paddingHorizontal: 16, paddingBottom: 14, backgroundColor: colors.surface, borderBottomWidth: 1, borderBottomColor: colors.border },
    title: { color: colors.text, fontWeight: "800", fontSize: 19 },
    slot: { marginBottom: 16, backgroundColor: colors.card, borderRadius: 14, padding: 12, borderWidth: 1, borderColor: colors.border },
    slotHead: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginBottom: 10 },
    slotTitle: { color: colors.text, fontWeight: "700", fontSize: 15 },
    miniBtn: { flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 7, paddingVertical: 5, borderRadius: 8, borderWidth: 1, borderColor: colors.border },
    miniBtnText: { color: colors.primary, fontSize: 10, fontWeight: "800" },
    slotBox: { flexDirection: "row", alignItems: "center", minHeight: 64 },
    slotImg: { width: 56, height: 56, borderRadius: 10, backgroundColor: colors.surface },
    slotItemName: { color: colors.text, marginLeft: 12, flex: 1 },
    removeBtn: { padding: 6 },
    slotEmpty: { flexDirection: "row", alignItems: "center", gap: 8 },
    slotEmptyText: { color: colors.textMuted },
    pickCard: { marginRight: 8, borderWidth: 2, borderColor: "transparent", borderRadius: 10 },
    pickImg: { width: 56, height: 56, borderRadius: 8, backgroundColor: colors.surface },
    polyBadge: { position: "absolute", top: 2, left: 2, backgroundColor: "rgba(56,189,248,0.9)", color: "#02111f", fontSize: 8, fontWeight: "800", paddingHorizontal: 3, borderRadius: 4 },
    polyScore: { position: "absolute", bottom: 2, right: 2, backgroundColor: "rgba(0,0,0,0.65)", color: "#fff", fontSize: 9, paddingHorizontal: 3, borderRadius: 4 },
    muted: { color: colors.textMuted, fontSize: 12, paddingVertical: 8 },
    bottom: { position: "absolute", left: 0, right: 0, bottom: 0, backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.border, padding: 16, paddingBottom: 28 },
    scoreRow: { flexDirection: "row", alignItems: "center", gap: 10, marginBottom: 10 },
    nameInput: { flex: 1, backgroundColor: colors.card, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 8, color: colors.text, borderWidth: 1, borderColor: colors.border },
    scorePill: { borderWidth: 1, borderRadius: 999, paddingHorizontal: 10, paddingVertical: 5 },
    scorePillText: { fontWeight: "800", fontSize: 12 },
    btnRow: { flexDirection: "row", gap: 12 },
    actBtn: { flex: 1, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6, paddingVertical: 13, borderRadius: 12 },
    scoreBtn: { backgroundColor: "rgba(168,85,247,0.12)", borderWidth: 1, borderColor: colors.primary },
    saveBtn: { backgroundColor: colors.primary },
    actText: { fontWeight: "800", fontSize: 14 },
  });
}
