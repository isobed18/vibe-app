import React, { useCallback, useEffect, useState } from "react";
import {
  View, Text, StyleSheet, TouchableOpacity, Image, ScrollView,
  ActivityIndicator, Alert, TextInput, Modal,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { useRouter } from "expo-router";
import { swipeApi, wardrobeApi } from "../src/services/api";
import { colorWithAlpha, normalizeMediaUrl } from "../src/constants/config";
import { useSettings } from "../src/context/SettingsContext";

type Item = {
  id: string;
  label: string;
  name: string;
  image_url: string;
  thumbnail_url?: string;
  display_image_url?: string | null;
  model_image_url?: string | null;
  source?: "wardrobe" | "catalog";
  score?: number;
  ot_score?: number;
  slot_score?: number;
  style_score?: number;
  color_score?: number;
  confidence?: string;
};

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

function scorePercent(value: unknown): number {
  const n = Number(value);
  if (!Number.isFinite(n)) return 0;
  if (n >= 0 && n <= 1) return Math.round(n * 100);
  if (n >= -1 && n < 0) return Math.round(((n + 1) / 2) * 100);
  const bounded = Math.max(-20, Math.min(20, n));
  return Math.round((1 / (1 + Math.exp(-bounded))) * 100);
}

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
  const [scoreBreakdown, setScoreBreakdown] = useState<any | null>(null);
  const [saving, setSaving] = useState(false);
  const [name, setName] = useState("");
  const [aiSuggest, setAiSuggest] = useState<Record<string, Item[]>>({});
  const [polySuggest, setPolySuggest] = useState<Record<string, any[]>>({});
  const [savedItems, setSavedItems] = useState<Item[]>([]);
  const [preview, setPreview] = useState<{ slot: SlotKey; item: Item } | null>(null);

  const thumb = (u?: string | null) => (u ? normalizeMediaUrl(u) ?? u : undefined);
  const itemImage = (item?: Partial<Item> | null) =>
    thumb(item?.display_image_url || item?.thumbnail_url || item?.image_url);

  // Saved swipe items use Polyvore slot names — map them onto our taxonomy
  // so they can be offered inside the matching slot picker.
  const SAVED_SLOT_LABEL: Record<string, string> = {
    tops: "top", bottoms: "pants", shoes: "feet", outerwear: "jacket",
    bags: "bag", "all-body": "dress", accessories: "hat",
  };

  useEffect(() => {
    wardrobeApi.list().then(({ data }) => setItems((data.items ?? []).map((item: Item) => ({ ...item, source: "wardrobe" })))).catch(() => {});
    swipeApi.saved().then(({ data }) => {
      setSavedItems((data.items ?? []).map((it: any) => ({
        id: it.id,
        label: SAVED_SLOT_LABEL[it.category] ?? it.category ?? "top",
        name: it.name ?? "Kaydedilen parça",
        image_url: it.image_url,
        source: "catalog" as const,
      })));
    }).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const chosen = SLOTS.map((sl) => selected[sl.key]).filter(Boolean) as Item[];
  const itemsForSlot = (sl: typeof SLOTS[number]) => items.filter((i) => (sl.labels as readonly string[]).includes(i.label));
  const savedForSlot = (sl: typeof SLOTS[number]) =>
    savedItems.filter((i) => (sl.labels as readonly string[]).includes(i.label));

  const pick = (slot: SlotKey, item: Item | null) => {
    setSelected((p) => ({ ...p, [slot]: item }));
    setOpenSlot(null);
    setPreview(null);
    setScore(null);
    setScoreBreakdown(null);
  };

  const openPreview = (slot: SlotKey, item: Item) => setPreview({ slot, item });

  // FITB: let the model fill this slot from the wardrobe (seed = other chosen items).
  const autoFill = async (sl: typeof SLOTS[number]) => {
    const seed = chosen.filter((c) => c.id !== selected[sl.key]?.id).map((c) => c.id);
    if (!seed.length) { Alert.alert("Önce bir parça ekle", "Modelin tamamlaması için kombine en az bir parça koy."); return; }
    setBusySlot(sl.key);
    try {
      const { data } = await wardrobeApi.fillSlot(sl.cat, seed, "wardrobe", 3);
      const suggestions = (data.suggestions ?? []).map((suggestion: any) => ({
        ...(items.find((i) => i.id === suggestion.id) ?? suggestion),
        source: "wardrobe" as const,
        score: suggestion.score,
      }));
      setAiSuggest((p) => ({ ...p, [sl.key]: suggestions }));
      setOpenSlot(sl.key);
      if (!suggestions.length) Alert.alert("Öneri yok", "Dolabında bu kategoride uygun parça bulunamadı.");
      setBusySlot(null);
      return;
    } catch { Alert.alert("Hata", "Model şu an çalışmıyor olabilir."); }
    setBusySlot(null);
  };

  // CIR: catalog suggestions for this slot from Polyvore.
  const polyFill = async (sl: typeof SLOTS[number]) => {
    const seed = chosen.map((c) => c.id);
    if (!seed.length) { Alert.alert("Önce bir parça ekle", "Polyvore önerisi için kombine en az bir parça koy."); return; }
    setBusySlot(sl.key);
    try {
      const { data } = await wardrobeApi.fillSlot(sl.cat, seed, "polyvore", 3);
      const suggestions = (data.suggestions ?? []).map((p: any) => ({
        id: p.item_id,
        label: p.category || sl.cat,
        name: p.category || "Katalog parçası",
        image_url: p.image_url,
        source: "catalog" as const,
        score: p.score,
        ot_score: p.ot_score,
        slot_score: p.slot_score,
        style_score: p.style_score,
        color_score: p.color_score,
        confidence: p.confidence,
      }));
      setPolySuggest((p) => ({ ...p, [sl.key]: suggestions }));
      setOpenSlot(sl.key);
      if (!suggestions.length) Alert.alert("Öneri yok", "Katalogda bu kategori için uygun parça bulunamadı.");
    } catch (err: any) {
      const detail = err.response?.data?.detail;
      Alert.alert("Katalog AI hazır değil", typeof detail === "string" ? detail : "Polyvore önerisi alınamadı.");
    }
    setBusySlot(null);
  };

  const splitChosen = () => {
    const wardrobeIds = chosen.filter((c) => c.source !== "catalog").map((c) => c.id);
    const catalogItems = chosen
      .filter((c) => c.source === "catalog")
      .map((c) => ({ item_id: c.id, image_url: c.image_url, category: c.label, name: c.name }));
    return { wardrobeIds, catalogItems };
  };

  const getScore = async () => {
    if (chosen.length < 2) { Alert.alert("En az 2 parça", "Uyum skoru için kombinde en az 2 parça olmalı."); return; }
    setScoring(true);
    try {
      const { wardrobeIds, catalogItems } = splitChosen();
      const { data } = await wardrobeApi.scoreOutfit(wardrobeIds, catalogItems);
      setScore(data.score ?? null);
      setScoreBreakdown(data);
    } catch { Alert.alert("Hata", "Skor alınamadı."); }
    setScoring(false);
  };

  const save = async () => {
    if (chosen.length < 2) { Alert.alert("En az 2 parça", "Kaydetmek için kombinde en az 2 parça olmalı."); return; }
    setSaving(true);
    try {
      const { wardrobeIds, catalogItems } = splitChosen();
      await wardrobeApi.saveOutfit(wardrobeIds, name || undefined, catalogItems);
      Alert.alert("Kaydedildi ✨", "Kombinin kaydedildi. Kaydedilenler bölümünden ulaşabilirsin.", [
        { text: "Tamam", onPress: () => router.back() },
      ]);
    } catch { Alert.alert("Hata", "Kombin kaydedilemedi."); }
    setSaving(false);
  };

  const scorePct = score != null ? scorePercent(score) : null;
  const scoreColor = scorePct == null ? colors.textMuted : scorePct >= 66 ? "#22c55e" : scorePct >= 33 ? "#f59e0b" : "#ef4444";

  return (
    <View style={s.container}>
      <View style={s.header}>
        <TouchableOpacity onPress={() => router.back()} hitSlop={12}><Ionicons name="chevron-back" size={26} color={colors.text} /></TouchableOpacity>
        <Text style={s.title}>Kombin Oluştur</Text>
        <View style={{ width: 26 }} />
      </View>

      <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 170 }}>
        {chosen.length > 0 && (
          <View style={s.summary}>
            <Text style={s.summaryTitle}>Seçili parçalar</Text>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
              {chosen.map((it) => (
                <TouchableOpacity key={`${it.source ?? "wardrobe"}-${it.id}`} style={s.summaryChip} onPress={() => {
                  const slot = SLOTS.find((sl) => (sl.labels as readonly string[]).includes(it.label))?.key ?? "top";
                  openPreview(slot, it);
                }}>
                  <Image source={{ uri: itemImage(it) }} style={s.summaryImg} />
                  <Text style={s.summaryText} numberOfLines={1}>{it.name || it.label}</Text>
                  {it.source === "catalog" && <Text style={s.catalogMini}>Katalog</Text>}
                </TouchableOpacity>
              ))}
            </ScrollView>
          </View>
        )}
        {SLOTS.map((sl) => {
          const sel = selected[sl.key];
          const opts = itemsForSlot(sl);
          const savedOpts = savedForSlot(sl);
          const aiItems = aiSuggest[sl.key] ?? [];
          const polys = polySuggest[sl.key] ?? [];
          return (
            <View key={sl.key} style={s.slot}>
              <View style={s.slotHead}>
                <Text style={s.slotTitle}>{sl.title}</Text>
                <View style={{ flexDirection: "row", gap: 8 }}>
                  <TouchableOpacity style={s.miniBtn} onPress={() => setOpenSlot(openSlot === sl.key ? null : sl.key)}>
                    <Ionicons name="grid-outline" size={12} color={colors.textMuted} />
                    <Text style={[s.miniBtnText, { color: colors.textMuted }]}>Seç</Text>
                  </TouchableOpacity>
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
              <TouchableOpacity style={s.slotBox} onPress={() => sel ? openPreview(sl.key, sel) : setOpenSlot(openSlot === sl.key ? null : sl.key)}>
                {sel ? (
                  <>
                    <Image source={{ uri: itemImage(sel) }} style={s.slotImg} />
                    <Text style={s.slotItemName} numberOfLines={1}>{sel.name || sel.label}</Text>
                    {sel.source === "catalog" && <Text style={s.catalogPill}>Katalog</Text>}
                    <TouchableOpacity onPress={() => pick(sl.key, null)} style={s.removeBtn}><Ionicons name="close" size={16} color={colors.textMuted} /></TouchableOpacity>
                  </>
                ) : (
                  <View style={s.slotEmpty}><Ionicons name="add" size={22} color={colors.textMuted} /><Text style={s.slotEmptyText}>Parça seç</Text></View>
                )}
              </TouchableOpacity>

              {/* Inline picker */}
              {openSlot === sl.key && (
                <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginTop: 8 }}>
                  {opts.length === 0 && savedOpts.length === 0 && aiItems.length === 0 && polys.length === 0 && <Text style={s.muted}>Bu kategoride parça yok.</Text>}
                  {opts.map((it) => (
                    <TouchableOpacity key={it.id} style={s.pickCard} onPress={() => openPreview(sl.key, it)}>
                      <Image source={{ uri: itemImage(it) }} style={s.pickImg} />
                      <Text style={s.wardrobeBadge}>Dolap</Text>
                    </TouchableOpacity>
                  ))}
                  {savedOpts.map((it) => (
                    <TouchableOpacity key={`saved-${it.id}`} style={[s.pickCard, { borderColor: "#a78bfa" }]} onPress={() => openPreview(sl.key, it)}>
                      <Image source={{ uri: itemImage(it) }} style={s.pickImg} />
                      <Text style={s.savedBadge}>Kaydedilen</Text>
                    </TouchableOpacity>
                  ))}
                  {aiItems.map((it) => (
                    <TouchableOpacity key={`ai-${it.id}`} style={[s.pickCard, { borderColor: colors.primary }]} onPress={() => openPreview(sl.key, it)}>
                      <Image source={{ uri: itemImage(it) }} style={s.pickImg} />
                      <Text style={s.aiBadge}>AI</Text>
                      <Text style={s.polyScore}>{scorePercent(it.score ?? 0)}%</Text>
                    </TouchableOpacity>
                  ))}
                  {polys.map((p, i) => (
                    <TouchableOpacity
                      key={`p${i}`}
                      style={[s.pickCard, { borderColor: "#38bdf8" }]}
                      onPress={() => openPreview(sl.key, p)}
                    >
                      <Image source={{ uri: thumb(p.image_url) }} style={s.pickImg} />
                      <Text style={s.polyBadge}>Katalog</Text>
                      <Text style={s.polyScore}>{scorePercent(p.score ?? 0)}%</Text>
                    </TouchableOpacity>
                  ))}
                </ScrollView>
              )}
            </View>
          );
        })}
      </ScrollView>

      <Modal visible={!!preview} transparent animationType="fade" onRequestClose={() => setPreview(null)}>
        <View style={s.modalShade}>
          <View style={s.previewCard}>
            <View style={s.previewHeader}>
              <Text style={s.previewTitle} numberOfLines={1}>{preview?.item.name || preview?.item.label}</Text>
              <TouchableOpacity onPress={() => setPreview(null)} hitSlop={10}>
                <Ionicons name="close" size={24} color={colors.text} />
              </TouchableOpacity>
            </View>
            {preview?.item && (
              <>
                <Image source={{ uri: itemImage(preview.item) }} style={s.previewImage} />
                <View style={s.previewMetaRow}>
                  <Text style={s.previewPill}>{preview.item.source === "catalog" ? "Katalog" : "Dolap"}</Text>
                  <Text style={s.previewPill}>{preview.item.label}</Text>
                  {preview.item.confidence && <Text style={s.previewPill}>{preview.item.confidence}</Text>}
                </View>
                {preview.item.score != null && (
                  <Text style={s.previewScore}>
                    Uyum {scorePercent(preview.item.score ?? 0)}% · OT {scorePercent(preview.item.ot_score ?? 0)} · Stil {scorePercent(preview.item.style_score ?? 0)}
                  </Text>
                )}
                <TouchableOpacity style={s.previewSelectBtn} onPress={() => preview && pick(preview.slot, preview.item)}>
                  <Ionicons name="checkmark" size={18} color="#fff" />
                  <Text style={s.previewSelectText}>Bu parçayı seç</Text>
                </TouchableOpacity>
              </>
            )}
          </View>
        </View>
      </Modal>

      {/* Bottom action bar */}
      <View style={s.bottom}>
        <View style={s.scoreRow}>
          <TextInput style={s.nameInput} placeholder="Kombine isim ver (opsiyonel)" placeholderTextColor={colors.textMuted} value={name} onChangeText={setName} maxLength={60} />
          {scorePct != null && <View style={[s.scorePill, { borderColor: scoreColor }]}><Text style={[s.scorePillText, { color: scoreColor }]}>Uyum {scorePct}%</Text></View>}
        </View>
        {scoreBreakdown && (
          <Text style={s.breakdownText} numberOfLines={1}>
            OT {scorePercent(scoreBreakdown.ot_score ?? 0)} · Slot {scorePercent(scoreBreakdown.slot_score ?? 0)} · Stil {scorePercent(scoreBreakdown.style_score ?? 0)} · {scoreBreakdown.confidence ?? "medium"}
          </Text>
        )}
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
    summary: { marginBottom: 16, backgroundColor: colors.surface, borderRadius: 12, borderWidth: 1, borderColor: colors.border, padding: 10 },
    summaryTitle: { color: colors.text, fontSize: 13, fontWeight: "800", marginBottom: 8 },
    summaryChip: { width: 82, backgroundColor: colors.card, borderRadius: 10, borderWidth: 1, borderColor: colors.border, padding: 6 },
    summaryImg: { width: "100%", height: 58, borderRadius: 8, backgroundColor: colors.surface },
    summaryText: { color: colors.text, fontSize: 10, fontWeight: "700", marginTop: 5 },
    catalogMini: { color: "#38bdf8", fontSize: 9, fontWeight: "800", marginTop: 2 },
    slot: { marginBottom: 16, backgroundColor: colors.card, borderRadius: 14, padding: 12, borderWidth: 1, borderColor: colors.border },
    slotHead: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginBottom: 10 },
    slotTitle: { color: colors.text, fontWeight: "700", fontSize: 15 },
    miniBtn: { flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 7, paddingVertical: 5, borderRadius: 8, borderWidth: 1, borderColor: colors.border },
    miniBtnText: { color: colors.primary, fontSize: 10, fontWeight: "800" },
    slotBox: { flexDirection: "row", alignItems: "center", minHeight: 64 },
    slotImg: { width: 56, height: 56, borderRadius: 10, backgroundColor: colors.surface },
    slotItemName: { color: colors.text, marginLeft: 12, flex: 1 },
    catalogPill: { color: "#38bdf8", borderWidth: 1, borderColor: "#38bdf8", borderRadius: 999, paddingHorizontal: 7, paddingVertical: 3, fontSize: 10, fontWeight: "800" },
    removeBtn: { padding: 6 },
    slotEmpty: { flexDirection: "row", alignItems: "center", gap: 8 },
    slotEmptyText: { color: colors.textMuted },
    pickCard: { marginRight: 8, borderWidth: 2, borderColor: "transparent", borderRadius: 10 },
    pickImg: { width: 56, height: 56, borderRadius: 8, backgroundColor: colors.surface },
    wardrobeBadge: { position: "absolute", top: 2, left: 2, backgroundColor: "rgba(15,23,42,0.75)", color: "#fff", fontSize: 8, fontWeight: "800", paddingHorizontal: 3, borderRadius: 4 },
    savedBadge: { position: "absolute", top: 2, left: 2, backgroundColor: "rgba(167,139,250,0.85)", color: "#fff", fontSize: 8, fontWeight: "800", paddingHorizontal: 3, borderRadius: 4 },
    aiBadge: { position: "absolute", top: 2, left: 2, backgroundColor: colorWithAlpha(colors.primary, 0.92), color: "#fff", fontSize: 8, fontWeight: "800", paddingHorizontal: 3, borderRadius: 4 },
    polyBadge: { position: "absolute", top: 2, left: 2, backgroundColor: "rgba(56,189,248,0.9)", color: "#02111f", fontSize: 8, fontWeight: "800", paddingHorizontal: 3, borderRadius: 4 },
    polyScore: { position: "absolute", bottom: 2, right: 2, backgroundColor: "rgba(0,0,0,0.65)", color: "#fff", fontSize: 9, paddingHorizontal: 3, borderRadius: 4 },
    muted: { color: colors.textMuted, fontSize: 12, paddingVertical: 8 },
    modalShade: { flex: 1, backgroundColor: "rgba(0,0,0,0.72)", alignItems: "center", justifyContent: "center", padding: 18 },
    previewCard: { width: "100%", maxWidth: 420, backgroundColor: colors.surface, borderRadius: 20, borderWidth: 1, borderColor: colors.border, padding: 14 },
    previewHeader: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 12, marginBottom: 12 },
    previewTitle: { color: colors.text, fontSize: 18, fontWeight: "900", flex: 1 },
    previewImage: { width: "100%", height: 260, borderRadius: 16, backgroundColor: colors.card, resizeMode: "contain" },
    previewMetaRow: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 12 },
    previewPill: { color: colors.text, backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border, borderRadius: 999, paddingHorizontal: 10, paddingVertical: 5, fontWeight: "800", fontSize: 12 },
    previewScore: { color: colors.textMuted, marginTop: 10, fontWeight: "700", fontSize: 12 },
    previewSelectBtn: { marginTop: 14, backgroundColor: colors.primary, borderRadius: 14, paddingVertical: 13, alignItems: "center", justifyContent: "center", flexDirection: "row", gap: 8 },
    previewSelectText: { color: "#fff", fontWeight: "900" },
    bottom: { position: "absolute", left: 0, right: 0, bottom: 0, backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.border, padding: 16, paddingBottom: 28 },
    scoreRow: { flexDirection: "row", alignItems: "center", gap: 10, marginBottom: 10 },
    nameInput: { flex: 1, backgroundColor: colors.card, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 8, color: colors.text, borderWidth: 1, borderColor: colors.border },
    scorePill: { borderWidth: 1, borderRadius: 999, paddingHorizontal: 10, paddingVertical: 5 },
    scorePillText: { fontWeight: "800", fontSize: 12 },
    breakdownText: { color: colors.textMuted, fontSize: 11, fontWeight: "700", marginBottom: 10 },
    btnRow: { flexDirection: "row", gap: 12 },
    actBtn: { flex: 1, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6, paddingVertical: 13, borderRadius: 12 },
    scoreBtn: { backgroundColor: colorWithAlpha(colors.primary, 0.12), borderWidth: 1, borderColor: colors.primary },
    saveBtn: { backgroundColor: colors.primary },
    actText: { fontWeight: "800", fontSize: 14 },
  });
}
