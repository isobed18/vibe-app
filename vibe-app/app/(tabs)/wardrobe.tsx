import React, { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Dimensions,
  FlatList,
  Image,
  Modal,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import * as ImagePicker from "expo-image-picker";
import { useFocusEffect, useRouter } from "expo-router";
import { colorWithAlpha, normalizeMediaUrl } from "../../src/constants/config";
import { wardrobeApi } from "../../src/services/api";
import { useSettings } from "../../src/context/SettingsContext";
import { useToast } from "../../src/context/ToastContext";

const { width: W } = Dimensions.get("window");
const ITEM_SIZE = (W - 48) / 3;

type WardrobeItem = {
  id: string;
  label: string;
  name: string;
  image_url: string;
  thumbnail_url: string;
  display_image_url?: string | null;
  model_image_url?: string | null;
  processed_image_url?: string | null;
  dominant_colors: string[];
  style_tags?: string[];
  ai_status?: string;
  has_embedding?: boolean;
};

const LABEL_OPTIONS = ["top", "pants", "skirt", "dress", "jacket", "coat", "feet", "bag", "shorts", "hat"] as const;

const sameStringList = (a?: string[] | null, b?: string[] | null) => {
  const left = a ?? [];
  const right = b ?? [];
  return left.length === right.length && left.every((value, index) => value === right[index]);
};

const sameWardrobeItem = (a: WardrobeItem, b: WardrobeItem) =>
  a.id === b.id &&
  a.label === b.label &&
  a.name === b.name &&
  a.image_url === b.image_url &&
  a.thumbnail_url === b.thumbnail_url &&
  a.display_image_url === b.display_image_url &&
  a.model_image_url === b.model_image_url &&
  a.processed_image_url === b.processed_image_url &&
  a.ai_status === b.ai_status &&
  a.has_embedding === b.has_embedding &&
  sameStringList(a.dominant_colors, b.dominant_colors) &&
  sameStringList(a.style_tags, b.style_tags);

const mergeWardrobeItems = (prev: WardrobeItem[], next: WardrobeItem[]) => {
  const prevById = new Map(prev.map((item) => [item.id, item]));
  let changed = prev.length !== next.length;
  const merged = next.map((item, index) => {
    const oldItem = prevById.get(item.id);
    if (prev[index]?.id !== item.id) changed = true;
    if (oldItem && sameWardrobeItem(oldItem, item)) return oldItem;
    changed = true;
    return item;
  });
  return changed ? merged : prev;
};

const sameByLabel = (a: Record<string, number>, b: Record<string, number>) => {
  const leftKeys = Object.keys(a);
  const rightKeys = Object.keys(b);
  return leftKeys.length === rightKeys.length && leftKeys.every((key) => a[key] === b[key]);
};

// ── Add Item Modal ────────────────────────────────────────────────────────────
function AddItemModal({
  visible,
  onClose,
  onAdded,
}: {
  visible: boolean;
  onClose: () => void;
  onAdded: () => void;
}) {
  const { colors } = useSettings();
  const { showToast } = useToast();
  const m = getStylesM(colors);

  const [imageUri, setImageUri] = useState<string | null>(null);
  const [segmentPreviewUri, setSegmentPreviewUri] = useState<string | null>(null);
  const [segmentWarning, setSegmentWarning] = useState<string | null>(null);
  const [segmentApproved, setSegmentApproved] = useState(false);
  const [segmenting, setSegmenting] = useState(false);
  const [uploading, setUploading] = useState(false);

  const resetSegment = () => {
    setSegmentPreviewUri(null);
    setSegmentWarning(null);
    setSegmentApproved(false);
  };

  const pickImage = async () => {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) return Alert.alert("Permission denied");
    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: "images",
      allowsEditing: true,
      aspect: [3, 4],
      quality: 0.85,
    });
    if (!result.canceled && result.assets[0]) {
      setImageUri(result.assets[0].uri);
      resetSegment();
    }
  };

  const takePhoto = async () => {
    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) return Alert.alert("Camera permission denied");
    const result = await ImagePicker.launchCameraAsync({
      allowsEditing: true,
      aspect: [3, 4],
      quality: 0.85,
    });
    if (!result.canceled && result.assets[0]) {
      setImageUri(result.assets[0].uri);
      resetSegment();
    }
  };

  const imageFormData = () => {
    if (!imageUri) return null;
    const formData = new FormData();
    const filename = imageUri.split("/").pop() ?? "item.jpg";
    const ext = filename.split(".").pop() ?? "jpg";
    formData.append("image", { uri: imageUri, name: filename, type: `image/${ext === "jpg" ? "jpeg" : ext}` } as any);
    return formData;
  };

  const requestSegmentPreview = async () => {
    const formData = imageFormData();
    if (!formData) return;
    setSegmenting(true);
    try {
      const { data } = await wardrobeApi.segmentPreview(formData);
      const mime = data.mime_type ?? "image/jpeg";
      setSegmentPreviewUri(`data:${mime};base64,${data.image_b64}`);
      setSegmentWarning(data.warning ?? null);
      setSegmentApproved(false);
    } catch {
      Alert.alert("Segment alınamadı", "Model şu an segment çıkaramadı. Fotoğrafı daha temiz arka planla tekrar dene.");
    } finally {
      setSegmenting(false);
    }
  };

  const submit = async () => {
    if (!imageUri) return Alert.alert("Pick an image first");
    if (!segmentPreviewUri) {
      await requestSegmentPreview();
      return;
    }
    if (!segmentApproved) {
      return Alert.alert("Segmenti onayla", "Kıyafetin kırpılmış halini kontrol et. Kötü görünüyorsa temiz arka planla yeniden çek.");
    }
    try {
      setUploading(true);
      const formData = imageFormData();
      if (!formData) return;
      const { data } = await wardrobeApi.addItem(formData);
      const tags = data.style_tags ?? data.ai_annotation?.style_tags ?? [];
      const finish = () => {
        setImageUri(null);
        resetSegment();
        onAdded();
        onClose();
      };
      if (data.ai_annotation || tags.length) {
        showToast({
          title: "AI analysis ready",
          message: [data.name, data.label, tags.length ? tags.slice(0, 4).join(", ") : null].filter(Boolean).join(" · "),
          variant: "success",
        });
      } else {
        showToast({ title: "Item saved", message: "AI metadata is still pending.", variant: "info" });
      }
      finish();
    } catch (err: any) {
      Alert.alert("Yükleme başarısız", err.response?.data?.detail ?? "Bir şey ters gitti");
    } finally {
      setUploading(false);
    }
  };

  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet">
      <View style={m.container}>
        <View style={m.header}>
          <Text style={m.title}>Add to Wardrobe</Text>
          <TouchableOpacity onPress={onClose}>
            <Ionicons name="close" size={26} color={colors.text} />
          </TouchableOpacity>
        </View>

        <ScrollView contentContainerStyle={{ paddingBottom: 40 }}>
          {/* Image picker */}
          <TouchableOpacity style={m.imagePicker} onPress={pickImage}>
            {imageUri ? (
              <Image source={{ uri: imageUri }} style={m.previewImage} />
            ) : (
              <View style={m.imagePlaceholder}>
                <Ionicons name="image-outline" size={48} color={colors.textMuted} />
                <Text style={m.placeholderText}>Tap to pick photo</Text>
              </View>
            )}
          </TouchableOpacity>

          {imageUri && (
            <View style={m.segmentBox}>
              <View style={m.segmentHeader}>
                <Ionicons name="cut-outline" size={18} color={colors.primary} />
                <Text style={m.segmentTitle}>Segment kontrolü</Text>
              </View>
              <Text style={m.segmentText}>
                Önce AI kırpılmış halini kontrol et. Kıyafet kötü ayrıldıysa ürünü daha düz açıyla, temiz arka plan önünde tekrar çek.
              </Text>
              {segmenting ? (
                <View style={m.segmentLoading}>
                  <ActivityIndicator color={colors.primary} />
                  <Text style={m.segmentText}>Segment çıkarılıyor...</Text>
                </View>
              ) : segmentPreviewUri ? (
                <>
                  <Image source={{ uri: segmentPreviewUri }} style={m.segmentPreview} />
                  {!!segmentWarning && <Text style={m.segmentWarning}>{segmentWarning}</Text>}
                  <View style={m.segmentActions}>
                    <TouchableOpacity style={m.secondaryBtn} onPress={pickImage}>
                      <Ionicons name="refresh" size={18} color={colors.primary} />
                      <Text style={m.secondaryBtnText}>Yeniden seç</Text>
                    </TouchableOpacity>
                    <TouchableOpacity style={[m.secondaryBtn, segmentApproved && m.segmentApproved]} onPress={() => setSegmentApproved(true)}>
                      <Ionicons name={segmentApproved ? "checkmark-circle" : "checkmark"} size={18} color={segmentApproved ? "#fff" : colors.primary} />
                      <Text style={[m.secondaryBtnText, segmentApproved && { color: "#fff" }]}>Onayla</Text>
                    </TouchableOpacity>
                  </View>
                </>
              ) : (
                <TouchableOpacity style={m.segmentPreviewBtn} onPress={requestSegmentPreview}>
                  <Ionicons name="sparkles" size={18} color="#fff" />
                  <Text style={m.segmentPreviewBtnText}>Segmenti göster</Text>
                </TouchableOpacity>
              )}
            </View>
          )}

          <View style={m.btnRow}>
            <TouchableOpacity style={m.secondaryBtn} onPress={pickImage}>
              <Ionicons name="images-outline" size={18} color={colors.primary} />
              <Text style={m.secondaryBtnText}>Gallery</Text>
            </TouchableOpacity>
            <TouchableOpacity style={m.secondaryBtn} onPress={takePhoto}>
              <Ionicons name="camera-outline" size={18} color={colors.primary} />
              <Text style={m.secondaryBtnText}>Camera</Text>
            </TouchableOpacity>
          </View>

          <View style={m.aiInfoBox}>
            <Ionicons name="sparkles" size={18} color={colors.primary} />
            <Text style={m.aiInfoText}>
              Fotoğrafı yükleyince AI kategori, isim ve stil etiketlerini otomatik çıkarır.
            </Text>
          </View>

          <TouchableOpacity
            style={[m.submitBtn, (!imageUri || uploading || segmenting) && { opacity: 0.5 }]}
            onPress={submit}
            disabled={!imageUri || uploading || segmenting}
          >
            {uploading || segmenting ? (
              <View style={m.uploadingRow}>
                <ActivityIndicator color="#fff" />
                <Text style={m.uploadingText}>{segmenting ? "Segment çıkarılıyor..." : "AI analiz ediyor..."}</Text>
              </View>
            ) : (
              <Text style={m.submitBtnText}>{segmentPreviewUri && segmentApproved ? "AI ile gardıroba ekle" : "Segmenti kontrol et"}</Text>
            )}
          </TouchableOpacity>
        </ScrollView>
      </View>
    </Modal>
  );
}

// Outfit Recommendation Modal (Outfit Transformer - 3 modes)
// Mode 1: outfits  -> best full outfits assembled from your own wardrobe (CP)
// Mode 2: complete -> items from your wardrobe that complete a seed item (CIR)
// Mode 3: polyvore -> items from the full Polyvore catalog that complete it (CIR/KNN)
const LOADING_MSGS = [
  "Uyum skoru hesaplaniyor...",
  "Dolaptaki parcalar karsilastiriliyor...",
  "Tamamlayici parcalar araniyor...",
  "Neredeyse hazir...",
];

type RecommendationMode = "outfits" | "complete" | "polyvore";

const recommendationModes = (seedCount: number) => [
  { key: "outfits" as const, label: seedCount ? (seedCount > 1 ? "Bu parcalarla kombin" : "Bu parcayla kombin") : "Dolaptan kombin" },
  ...(seedCount
    ? [
        { key: "complete" as const, label: "Dolaptan tamamla" },
        { key: "polyvore" as const, label: "Polyvore katalog" },
      ]
    : []),
];

function scorePercent(value: unknown): number {
  const n = Number(value);
  if (!Number.isFinite(n)) return 0;
  if (n >= 0 && n <= 1) return Math.round(n * 100);
  if (n >= -1 && n < 0) return Math.round(((n + 1) / 2) * 100);
  const bounded = Math.max(-20, Math.min(20, n));
  return Math.round((1 / (1 + Math.exp(-bounded))) * 100);
}

const SLOT_TITLES: Record<string, string> = {
  tops: "Üst Giyim",
  bottoms: "Alt Giyim",
  outerwear: "Dış Giyim",
  shoes: "Ayakkabı",
  bags: "Çanta",
  accessories: "Aksesuar",
  "all-body": "Elbise / Tulum",
};

function OutfitModal({
  visible,
  onClose,
  items,
  completeItemIds,
}: {
  visible: boolean;
  onClose: () => void;
  items: WardrobeItem[];
  completeItemIds?: string[];
}) {
  const { colors } = useSettings();
  const m = getRecStyles(colors);

  const seedIds = completeItemIds ?? [];
  const [outfits, setOutfits] = useState<any[]>([]);
  const [complements, setComplements] = useState<any[]>([]);
  const [groupedComplements, setGroupedComplements] = useState<Record<string, any[]> | null>(null);
  const [loading, setLoading] = useState(false);
  const [msgIdx, setMsgIdx] = useState(0);
  const [mode, setMode] = useState<RecommendationMode>("outfits");
  const [backend, setBackend] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [detailItem, setDetailItem] = useState<any | null>(null);

  const thumb = (url?: string | null) => (url ? normalizeMediaUrl(url) ?? url : undefined);
  const itemDisplayImage = (item?: Partial<WardrobeItem> | null) =>
    thumb(item?.display_image_url || item?.thumbnail_url || item?.image_url);
  const byId = (id: string) => items.find((i) => i.id === id);

  useEffect(() => {
    if (!loading) return;
    const t = setInterval(() => setMsgIdx((i) => (i + 1) % LOADING_MSGS.length), 1100);
    return () => clearInterval(t);
  }, [loading]);

  const errorDetail = (err: any, fallback: string) => {
    const detail = err?.response?.data?.detail;
    return typeof detail === "string" ? detail : fallback;
  };

  const seedKey = seedIds.join(",");

  const run = useCallback(async (nextMode: RecommendationMode = mode) => {
    setLoading(true);
    setOutfits([]);
    setComplements([]);
    setGroupedComplements(null);
    setBackend(null);
    setWarning(null);
    setDetailItem(null);
    setMode(nextMode);
    setMsgIdx(0);
    try {
      if (nextMode === "complete" && seedIds.length) {
        const { data } = await wardrobeApi.completeLook(seedIds, 8);
        setComplements(data.complements ?? []);
        setGroupedComplements(data.complements_by_category ?? null);
        setBackend(data.model_backend ?? data.backend ?? null);
      } else if (nextMode === "polyvore" && seedIds.length) {
        const { data } = await wardrobeApi.recommendFromPolyvore(seedIds, "", 8, 3);
        setComplements(data.suggestions ?? []);
        setGroupedComplements(data.suggestions_by_category ?? null);
        setBackend(data.model_backend ?? data.backend ?? null);
      } else {
        const { data } = await wardrobeApi.recommendOutfits(8, seedIds.length ? seedIds : undefined);
        setOutfits(data.recommendations ?? []);
        setBackend(data.model_backend ?? data.backend ?? null);
        setWarning(data.warning ?? null);
      }
    } catch (err: any) {
      Alert.alert("Oneri alinamadi", errorDetail(err, "Model ya da dolap verisi hazir degil."));
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seedKey, mode]);

  useEffect(() => {
    if (!visible) return;
    run(seedIds.length ? "complete" : "outfits");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visible, seedKey]);

  const visibleOutfits = seedIds.length
    ? outfits.filter((o) => seedIds.every((sid) => (o.items ?? []).some((it: any) => it.id === sid)))
    : outfits;

  const renderComplement = (entry: any, i: number) => {
    const item = entry.item ?? entry;
    const score = entry.score ?? item.score ?? 0;
    const imageUrl = itemDisplayImage(item);
    return (
      <TouchableOpacity key={`${item.id ?? item.item_id ?? i}`} style={m.outfitCard} activeOpacity={0.85} onPress={() => setDetailItem({ ...item, score, model_backend: entry.model_backend })}>
        <View style={m.scoreChip}><Text style={m.scoreChipText}>Uyum {scorePercent(score)}%</Text></View>
        <View style={m.complementRow}>
          {!!imageUrl && <Image source={{ uri: imageUrl }} style={m.complementThumb} />}
          <View style={{ flex: 1 }}>
            <Text style={m.complementTitle} numberOfLines={1}>{item.name || item.category || item.label || "Onerilen parca"}</Text>
            <Text style={m.complementMeta} numberOfLines={1}>{item.label || item.category || "catalog"}{entry.model_backend ? ` - ${entry.model_backend}` : ""}</Text>
          </View>
        </View>
      </TouchableOpacity>
    );
  };

  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet">
      <View style={m.container}>
        <View style={m.header}>
          <Text style={m.title}>Kombin Onerisi</Text>
          <TouchableOpacity onPress={onClose}><Ionicons name="close" size={26} color={colors.text} /></TouchableOpacity>
        </View>

        {loading ? (
          <View style={m.loadingWrap}>
            <ActivityIndicator color={colors.primary} size="large" />
            <Text style={m.loadingText}>{LOADING_MSGS[msgIdx]}</Text>
          </View>
        ) : (
          <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 40 }}>
            <View style={m.stylePresetRow}>
              {recommendationModes(seedIds.length).map((preset) => {
                const active = mode === preset.key;
                return (
                  <TouchableOpacity
                    key={preset.key}
                    style={[m.presetChip, active && m.presetChipActive]}
                    onPress={() => run(preset.key)}
                  >
                    <Text style={[m.presetChipText, active && m.presetChipTextActive]}>{preset.label}</Text>
                  </TouchableOpacity>
                );
              })}
            </View>
            {seedIds.length > 0 && (
              <View style={m.seedRow}>
                {seedIds.map((sid) =>
                  byId(sid) ? (
                    <Image key={sid} source={{ uri: itemDisplayImage(byId(sid)) }} style={m.seedThumb} />
                  ) : null
                )}
                <Text style={m.seedText}>
                  {seedIds.length > 1 ? `${seedIds.length} secili parca referans aliniyor` : "Secili parca referans aliniyor"}
                </Text>
              </View>
            )}
            {!!backend && (
              <Text style={m.backendText}>Model: {backend}{warning ? ` - ${warning}` : ""}</Text>
            )}
            {mode === "outfits" && visibleOutfits.map((o, i) => {
              const score = o.score ?? o.combined_score ?? o.style_match_score ?? 0;
              return (
                <View key={i} style={m.outfitCard}>
                  <View style={m.scoreChip}><Text style={m.scoreChipText}>Uyum {scorePercent(score)}%</Text></View>
                  <View style={m.outfitRow}>
                    {(o.items ?? []).map((it: any) => {
                      const full = { ...it, ...(byId(it.id) ?? {}), score };
                      return (
                      <TouchableOpacity key={it.id} style={[m.outfitItem, seedIds.includes(it.id) && m.outfitItemPinned]} onPress={() => setDetailItem(full)}>
                        <Image source={{ uri: itemDisplayImage(full) }} style={m.outfitThumb} />
                        <Text style={m.itemLabel} numberOfLines={1}>{it.label}</Text>
                      </TouchableOpacity>
                    );})}
                  </View>
                </View>
              );
            })}
            {mode !== "outfits" && groupedComplements && Object.keys(groupedComplements).length > 0
              ? Object.entries(groupedComplements).map(([slot, entries]) => (
                  <View key={slot}>
                    <Text style={m.slotHeader}>{SLOT_TITLES[slot] ?? slot}</Text>
                    {(entries as any[]).map((entry, i) => renderComplement(entry, i))}
                  </View>
                ))
              : mode !== "outfits" && complements.map((entry, i) => renderComplement(entry, i))}
            {mode === "outfits" && !visibleOutfits.length && <Text style={m.empty}>Tam kombin icin dolapta en az iki uyumlu parca olmali.</Text>}
            {mode !== "outfits" && !complements.length && <Text style={m.empty}>Bu mod icin henuz onerilecek parca yok.</Text>}
          </ScrollView>
        )}
        {detailItem && (
          <View style={m.detailOverlay}>
            <View style={m.detailCard}>
              <View style={m.detailHeader}>
                <Text style={m.detailTitle} numberOfLines={1}>{detailItem.name || detailItem.category || detailItem.label || "Parça detayı"}</Text>
                <TouchableOpacity onPress={() => setDetailItem(null)} hitSlop={10}>
                  <Ionicons name="close" size={24} color={colors.text} />
                </TouchableOpacity>
              </View>
              {!!itemDisplayImage(detailItem) && <Image source={{ uri: itemDisplayImage(detailItem) }} style={m.detailImage} />}
              <View style={m.detailPills}>
                <Text style={m.detailPill}>{detailItem.source === "catalog" || detailItem.item_id ? "Katalog" : "Dolap"}</Text>
                <Text style={m.detailPill}>{detailItem.label || detailItem.category || "parça"}</Text>
                {detailItem.model_backend && <Text style={m.detailPill}>{detailItem.model_backend}</Text>}
              </View>
              {detailItem.score != null && (
                <Text style={m.detailScore}>Uyum {scorePercent(detailItem.score ?? 0)}%</Text>
              )}
            </View>
          </View>
        )}
      </View>
    </Modal>
  );
}

function getRecStyles(colors: any) {
  return StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.bg },
    header: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", padding: 16, paddingTop: 52 },
    title: { color: colors.text, fontWeight: "800", fontSize: 20 },
    tabs: { flexDirection: "row", gap: 10, paddingHorizontal: 16, marginBottom: 8 },
    loadingWrap: { alignItems: "center", justifyContent: "center", paddingTop: 80, gap: 16 },
    loadingText: { color: colors.textMuted, fontSize: 14, fontWeight: "600" },
    outfitCard: { backgroundColor: colors.card, borderRadius: 16, padding: 12, marginBottom: 12, borderWidth: 1, borderColor: colors.border },
    scoreChip: { alignSelf: "flex-start", backgroundColor: colorWithAlpha(colors.primary, 0.15), borderRadius: 999, paddingHorizontal: 10, paddingVertical: 3, marginBottom: 10 },
    scoreChipText: { color: colors.primary, fontWeight: "800", fontSize: 12 },
    outfitRow: { flexDirection: "row", flexWrap: "wrap", gap: 10 },
    outfitItem: { alignItems: "center", width: 70 },
    outfitItemPinned: { borderWidth: 2, borderColor: colors.primary, borderRadius: 12, padding: 2 },
    outfitThumb: { width: 64, height: 64, borderRadius: 10, backgroundColor: colors.surface },
    itemLabel: { color: colors.textMuted, fontSize: 10, marginTop: 4 },
    backendText: { color: colors.textMuted, fontSize: 11, fontWeight: "700", marginBottom: 10 },
    slotHeader: { color: colors.text, fontSize: 14, fontWeight: "800", marginTop: 10, marginBottom: 8, textTransform: "capitalize" },
    complementRow: { flexDirection: "row", alignItems: "center", gap: 12 },
    complementThumb: { width: 68, height: 78, borderRadius: 10, backgroundColor: colors.surface },
    complementTitle: { color: colors.text, fontSize: 14, fontWeight: "800" },
    complementMeta: { color: colors.textMuted, fontSize: 12, fontWeight: "600", marginTop: 3 },
    detailOverlay: {
      ...StyleSheet.absoluteFillObject,
      backgroundColor: "rgba(0,0,0,0.68)",
      alignItems: "center",
      justifyContent: "center",
      padding: 18,
    },
    detailCard: { width: "100%", maxWidth: 420, backgroundColor: colors.surface, borderRadius: 20, borderWidth: 1, borderColor: colors.border, padding: 14 },
    detailHeader: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 12, marginBottom: 12 },
    detailTitle: { color: colors.text, fontSize: 18, fontWeight: "900", flex: 1 },
    detailImage: { width: "100%", height: 260, borderRadius: 16, backgroundColor: colors.card, resizeMode: "contain" },
    detailPills: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 12 },
    detailPill: { color: colors.text, backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border, borderRadius: 999, paddingHorizontal: 10, paddingVertical: 5, fontWeight: "800", fontSize: 12 },
    detailScore: { color: colors.primary, marginTop: 12, fontWeight: "900", fontSize: 14 },
    seedRow: { flexDirection: "row", alignItems: "center", gap: 12, marginBottom: 14 },
    seedThumb: { width: 56, height: 56, borderRadius: 10, backgroundColor: colors.surface },
    seedText: { color: colors.text, fontSize: 14, fontWeight: "600", flex: 1 },
    stylePresetRow: { flexDirection: "row", gap: 8, marginBottom: 14 },
    presetChip: { borderWidth: 1, borderColor: colors.border, borderRadius: 999, paddingHorizontal: 12, paddingVertical: 7, backgroundColor: colors.card },
    presetChipActive: { borderColor: colors.primary, backgroundColor: colorWithAlpha(colors.primary, 0.14) },
    presetChipText: { color: colors.textMuted, fontSize: 12, fontWeight: "800" },
    presetChipTextActive: { color: colors.primary },
    grid: { flexDirection: "row", flexWrap: "wrap", gap: 10 },
    gridCard: { width: "30%", aspectRatio: 0.8, backgroundColor: colors.card, borderRadius: 12, overflow: "hidden", borderWidth: 1, borderColor: colors.border },
    gridThumb: { width: "100%", height: "78%", backgroundColor: colors.surface },
    gridScore: { position: "absolute", top: 6, right: 6, backgroundColor: "rgba(0,0,0,0.6)", borderRadius: 8, paddingHorizontal: 6, paddingVertical: 2 },
    gridScoreText: { color: "#fff", fontSize: 11, fontWeight: "700" },
    empty: { color: colors.textMuted, textAlign: "center", marginTop: 40, fontSize: 14 },
  });
}

// ── Virtual Try-On Section ──────────────────────────────────────────────────
function ItemDetailModal({
  item,
  visible,
  onClose,
  onUpdated,
  onRecommend,
}: {
  item: WardrobeItem | null;
  visible: boolean;
  onClose: () => void;
  onUpdated: (item: WardrobeItem) => void;
  onRecommend: (item: WardrobeItem) => void;
}) {
  const { colors } = useSettings();
  const s = getDetailStyles(colors);
  const [name, setName] = useState("");
  const [label, setLabel] = useState<string>("top");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!item) return;
    setName(item.name || "");
    setLabel(item.label || "top");
  }, [item]);

  if (!item) return null;

  const imageUrl = normalizeMediaUrl(item.image_url) ?? undefined;
  const tags = item.style_tags ?? [];

  const save = async () => {
    const trimmed = name.trim();
    if (!trimmed) return Alert.alert("İsim gerekli", "Parçayı ayırt etmek için bir isim yaz.");
    setSaving(true);
    try {
      const { data } = await wardrobeApi.updateItem(item.id, { name: trimmed, label });
      onUpdated(data);
      Alert.alert("Kaydedildi", "Parça bilgileri güncellendi.");
    } catch (err: any) {
      Alert.alert("Kaydedilemedi", err.response?.data?.detail ?? "Bir şey ters gitti.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet">
      <View style={s.container}>
        <View style={s.header}>
          <Text style={s.title}>Parça Detayı</Text>
          <TouchableOpacity onPress={onClose}>
            <Ionicons name="close" size={26} color={colors.text} />
          </TouchableOpacity>
        </View>
        <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 40 }}>
          <Image source={{ uri: imageUrl }} style={s.heroImage} />

          <Text style={s.label}>İsim</Text>
          <TextInput
            value={name}
            onChangeText={setName}
            placeholder="Parçaya isim ver"
            placeholderTextColor={colors.textMuted}
            style={s.input}
            maxLength={200}
          />

          <Text style={s.label}>Kategori</Text>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
            {LABEL_OPTIONS.map((option) => {
              const active = option === label;
              return (
                <TouchableOpacity
                  key={option}
                  style={[s.chip, active && s.chipActive]}
                  onPress={() => setLabel(option)}
                >
                  <Text style={[s.chipText, active && s.chipTextActive]}>{option}</Text>
                </TouchableOpacity>
              );
            })}
          </ScrollView>

          <View style={s.metaGrid}>
            <View style={s.metaBox}>
              <Text style={s.metaLabel}>AI Durumu</Text>
              <Text style={s.metaValue}>{item.ai_status || "unknown"}</Text>
            </View>
            <View style={s.metaBox}>
              <Text style={s.metaLabel}>Embedding</Text>
              <Text style={s.metaValue}>{item.has_embedding ? "hazır" : "bekliyor"}</Text>
            </View>
          </View>

          {!!tags.length && (
            <>
              <Text style={s.label}>Stil Etiketleri</Text>
              <View style={s.tagWrap}>
                {tags.map((tag) => (
                  <Text key={tag} style={s.tag}>{tag.replace(/_/g, " ")}</Text>
                ))}
              </View>
            </>
          )}

          {!!item.dominant_colors?.length && (
            <>
              <Text style={s.label}>Renkler</Text>
              <View style={s.colorRow}>
                {item.dominant_colors.map((color, idx) => (
                  <View key={`${color}-${idx}`} style={[s.colorSwatch, { backgroundColor: color }]} />
                ))}
              </View>
            </>
          )}

          <View style={s.actionRow}>
            <TouchableOpacity style={[s.actionBtn, s.secondaryBtn]} onPress={save} disabled={saving}>
              {saving ? <ActivityIndicator color={colors.primary} /> : <Text style={s.secondaryText}>Kaydet</Text>}
            </TouchableOpacity>
            <TouchableOpacity style={[s.actionBtn, s.primaryBtn]} onPress={() => onRecommend(item)}>
              <Ionicons name="sparkles" size={17} color="#fff" />
              <Text style={s.primaryText}>Kombin öner</Text>
            </TouchableOpacity>
          </View>
        </ScrollView>
      </View>
    </Modal>
  );
}


function getDetailStyles(colors: any) {
  return StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.bg },
    header: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", padding: 16, paddingTop: 52 },
    title: { color: colors.text, fontWeight: "800", fontSize: 20 },
    heroImage: { width: "100%", aspectRatio: 0.85, borderRadius: 14, backgroundColor: colors.surface, marginBottom: 18 },
    label: { color: colors.text, fontSize: 13, fontWeight: "800", marginBottom: 8, marginTop: 12 },
    input: { color: colors.text, backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 11 },
    chip: { borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, borderRadius: 999, paddingHorizontal: 12, paddingVertical: 8 },
    chipActive: { borderColor: colors.primary, backgroundColor: colorWithAlpha(colors.primary, 0.14) },
    chipText: { color: colors.textMuted, fontSize: 12, fontWeight: "800" },
    chipTextActive: { color: colors.primary },
    metaGrid: { flexDirection: "row", gap: 10, marginTop: 16 },
    metaBox: { flex: 1, backgroundColor: colors.card, borderRadius: 10, borderWidth: 1, borderColor: colors.border, padding: 10 },
    metaLabel: { color: colors.textMuted, fontSize: 11, fontWeight: "700" },
    metaValue: { color: colors.text, fontSize: 13, fontWeight: "800", marginTop: 4 },
    tagWrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
    tag: { color: "#22c55e", backgroundColor: "rgba(34,197,94,0.12)", borderRadius: 999, paddingHorizontal: 10, paddingVertical: 6, fontSize: 12, fontWeight: "800" },
    colorRow: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
    colorSwatch: { width: 28, height: 28, borderRadius: 14, borderWidth: 1, borderColor: colors.border },
    actionRow: { flexDirection: "row", gap: 12, marginTop: 24 },
    actionBtn: { flex: 1, minHeight: 46, borderRadius: 12, alignItems: "center", justifyContent: "center", flexDirection: "row", gap: 6 },
    secondaryBtn: { borderWidth: 1, borderColor: colors.primary, backgroundColor: colorWithAlpha(colors.primary, 0.1) },
    primaryBtn: { backgroundColor: colors.primary },
    secondaryText: { color: colors.primary, fontWeight: "800" },
    primaryText: { color: "#fff", fontWeight: "800" },
  });
}


function TryOnSection({ items }: { items: WardrobeItem[] }) {
  const { colors, t } = useSettings();
  const s = getStylesS(colors);

  const [garmentSource, setGarmentSource] = useState<"wardrobe" | "gallery">("wardrobe");
  const [selectedGarment, setSelectedGarment] = useState<WardrobeItem | null>(null);
  const [garmentImageUri, setGarmentImageUri] = useState<string | null>(null);
  const [personImageUri, setPersonImageUri] = useState<string | null>(null);
  
  const [category, setCategory] = useState<"tops" | "bottoms" | "one-pieces">("tops");
  const [tryonResult, setTryonResult] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [triesLeft, setTriesLeft] = useState<number | null>(null);

  const pickGarmentImage = async (useCamera = false) => {
    const perm = useCamera
      ? await ImagePicker.requestCameraPermissionsAsync()
      : await ImagePicker.requestMediaLibraryPermissionsAsync();

    if (!perm.granted) {
      return Alert.alert("Hata / Error", "Permission denied");
    }

    const result = useCamera
      ? await ImagePicker.launchCameraAsync({
          allowsEditing: false, // use the whole photo; FASHN-VTON resizes/pads to 768x1024 (3:4)
          quality: 0.9,
        })
      : await ImagePicker.launchImageLibraryAsync({
          mediaTypes: "images",
          allowsEditing: false, // use the whole photo; FASHN-VTON resizes/pads to 768x1024 (3:4)
          quality: 0.9,
        });

    if (!result.canceled && result.assets[0]) {
      setGarmentImageUri(result.assets[0].uri);
    }
  };

  const pickPersonImage = async (useCamera = false) => {
    const perm = useCamera
      ? await ImagePicker.requestCameraPermissionsAsync()
      : await ImagePicker.requestMediaLibraryPermissionsAsync();

    if (!perm.granted) {
      return Alert.alert("Hata / Error", "Permission denied");
    }

    const result = useCamera
      ? await ImagePicker.launchCameraAsync({
          allowsEditing: false, // use the whole photo; FASHN-VTON resizes/pads to 768x1024 (3:4)
          quality: 0.9,
        })
      : await ImagePicker.launchImageLibraryAsync({
          mediaTypes: "images",
          allowsEditing: false, // use the whole photo; FASHN-VTON resizes/pads to 768x1024 (3:4)
          quality: 0.9,
        });

    if (!result.canceled && result.assets[0]) {
      setPersonImageUri(result.assets[0].uri);
    }
  };

  const handleTryOn = async () => {
    if (garmentSource === "wardrobe" && !selectedGarment) return Alert.alert("Hata / Error", "Dolaptan bir kıyafet seçin.");
    if (garmentSource === "gallery" && !garmentImageUri) return Alert.alert("Hata / Error", "Galeriden bir kıyafet fotoğrafı seçin.");
    if (!personImageUri) return Alert.alert("Hata / Error", "Kendi fotoğrafınızı seçin.");

    setLoading(true);
    try {
      const formData = new FormData();
      formData.append("category", category);

      if (garmentSource === "wardrobe" && selectedGarment) {
        formData.append("garment_id", selectedGarment.id);
      } else if (garmentSource === "gallery" && garmentImageUri) {
        const filename = garmentImageUri.split("/").pop() ?? "garment.jpg";
        const ext = filename.split(".").pop() ?? "jpg";
        formData.append("garment_image", {
          uri: garmentImageUri,
          name: filename,
          type: `image/${ext === "jpg" ? "jpeg" : ext}`,
        } as any);
      }

      const filename = personImageUri.split("/").pop() ?? "person.jpg";
      const ext = filename.split(".").pop() ?? "jpg";
      formData.append("person_image", {
        uri: personImageUri,
        name: filename,
        type: `image/${ext === "jpg" ? "jpeg" : ext}`,
      } as any);

      const { data } = await wardrobeApi.tryOn(formData);
      if (data.image_b64) {
        setTryonResult(data.image_b64);
        setTriesLeft(data.tries_left);
        Alert.alert("Başarılı / Success", "Sanal deneme tamamlandı!");
      } else {
        Alert.alert("Hata / Error", "Sanal deneme başarısız oldu.");
      }
    } catch (err: any) {
      console.error(err);
      const detail = err.response?.data?.detail ?? "Sanal deneme servisinde hata oluştu.";
      Alert.alert("Hata / Error", detail);
    } finally {
      setLoading(false);
    }
  };

  return (
    <ScrollView contentContainerStyle={{ padding: 16, gap: 16 }}>
      {/* Garment Source Segmented Control */}
      <View style={s.tryonSourceBar}>
        <TouchableOpacity
          style={[s.tryonSourceBtn, garmentSource === "wardrobe" && s.tryonSourceBtnActive]}
          onPress={() => setGarmentSource("wardrobe")}
        >
          <Text style={[s.tryonSourceText, garmentSource === "wardrobe" && s.tryonSourceTextActive]}>
            Dolaptan Seç
          </Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={[s.tryonSourceBtn, garmentSource === "gallery" && s.tryonSourceBtnActive]}
          onPress={() => setGarmentSource("gallery")}
        >
          <Text style={[s.tryonSourceText, garmentSource === "gallery" && s.tryonSourceTextActive]}>
            Galeriden Yükle
          </Text>
        </TouchableOpacity>
      </View>

      {/* Garment Selector */}
      {garmentSource === "wardrobe" ? (
        <View style={s.tryonCard}>
          <Text style={s.tryonSectionTitle}>{t("choose_garment")}</Text>
          {items.length === 0 ? (
            <Text style={s.tryonMutedText}>Dolabınızda henüz kıyafet bulunmuyor.</Text>
          ) : (
            <FlatList
              horizontal
              data={items}
              keyExtractor={(item) => item.id}
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={{ gap: 10, paddingVertical: 8 }}
              renderItem={({ item }) => {
                const active = selectedGarment?.id === item.id;
                const thumbUrl = normalizeMediaUrl(item.thumbnail_url);
                return (
                  <TouchableOpacity
                    style={[s.tryonItemCard, active && s.tryonItemCardActive]}
                    onPress={() => setSelectedGarment(item)}
                  >
                    <Image source={{ uri: thumbUrl ?? undefined }} style={s.tryonItemThumb} />
                    <Text style={s.tryonItemLabel} numberOfLines={1}>{item.name || item.label}</Text>
                  </TouchableOpacity>
                );
              }}
            />
          )}
        </View>
      ) : (
        <View style={s.tryonCard}>
          <Text style={s.tryonSectionTitle}>Kıyafet Fotoğrafı Yükle</Text>
          <View style={{ flexDirection: "row", gap: 10, marginBottom: 14 }}>
            <TouchableOpacity style={s.tryonPhotoBtn} onPress={() => pickGarmentImage(false)}>
              <Ionicons name="images-outline" size={18} color="#fff" />
              <Text style={s.tryonPhotoBtnText}>Galeri</Text>
            </TouchableOpacity>
            <TouchableOpacity style={s.tryonPhotoBtn} onPress={() => pickGarmentImage(true)}>
              <Ionicons name="camera-outline" size={18} color="#fff" />
              <Text style={s.tryonPhotoBtnText}>Kamera</Text>
            </TouchableOpacity>
          </View>

          {garmentImageUri ? (
            <Image source={{ uri: garmentImageUri }} style={s.tryonSelectedImage} />
          ) : (
            <View style={s.tryonSelectedPlaceholder}>
              <Ionicons name="shirt-outline" size={48} color={colors.textMuted} />
              <Text style={s.tryonMutedText}>Kıyafet fotoğrafı seçilmedi</Text>
            </View>
          )}
        </View>
      )}

      {/* Category Selector */}
      <View style={s.tryonCard}>
        <Text style={s.tryonSectionTitle}>Kıyafet Türü / Garment Type</Text>
        <View style={s.tryonCategoryBar}>
          {(["tops", "bottoms", "one-pieces"] as const).map((cat) => {
            const active = category === cat;
            const label = cat === "tops" ? "Üst Giyim (Tops)" : cat === "bottoms" ? "Alt Giyim (Bottoms)" : "Elbise (One-piece)";
            return (
              <TouchableOpacity
                key={cat}
                style={[s.tryonCategoryBtn, active && s.tryonCategoryBtnActive]}
                onPress={() => setCategory(cat)}
              >
                <Text style={[s.tryonCategoryText, active && s.tryonCategoryTextActive]}>
                  {label}
                </Text>
              </TouchableOpacity>
            );
          })}
        </View>
      </View>

      {/* Person Photo Uploader */}
      <View style={s.tryonCard}>
        <Text style={s.tryonSectionTitle}>{t("choose_person_photo")}</Text>
        <View style={{ flexDirection: "row", gap: 10, marginBottom: 14 }}>
          <TouchableOpacity style={s.tryonPhotoBtn} onPress={() => pickPersonImage(false)}>
            <Ionicons name="images-outline" size={18} color="#fff" />
            <Text style={s.tryonPhotoBtnText}>Galeri</Text>
          </TouchableOpacity>
          <TouchableOpacity style={s.tryonPhotoBtn} onPress={() => pickPersonImage(true)}>
            <Ionicons name="camera-outline" size={18} color="#fff" />
            <Text style={s.tryonPhotoBtnText}>Kamera</Text>
          </TouchableOpacity>
        </View>

        {personImageUri ? (
          <Image source={{ uri: personImageUri }} style={s.tryonSelectedImage} />
        ) : (
          <View style={s.tryonSelectedPlaceholder}>
            <Ionicons name="person-outline" size={48} color={colors.textMuted} />
            <Text style={s.tryonMutedText}>Fotoğraf seçilmedi</Text>
          </View>
        )}
      </View>

      {/* Action Button & Tries left */}
      <View style={{ alignItems: "center", gap: 8, marginTop: 8 }}>
        {triesLeft !== null && (
          <Text style={s.triesLeftText}>
            {t("tries_left_msg")}{triesLeft}/3
          </Text>
        )}
        <TouchableOpacity
          style={[s.tryonActionBtn, ((garmentSource === "wardrobe" && !selectedGarment) || (garmentSource === "gallery" && !garmentImageUri) || !personImageUri) && { opacity: 0.5 }]}
          disabled={((garmentSource === "wardrobe" && !selectedGarment) || (garmentSource === "gallery" && !garmentImageUri) || !personImageUri) || loading}
          onPress={handleTryOn}
        >
          {loading ? (
            <ActivityIndicator color="#fff" />
          ) : (
            <Text style={s.tryonActionBtnText}>{t("try_on_btn")}</Text>
          )}
        </TouchableOpacity>
      </View>

      {/* Result Display */}
      {tryonResult && (
        <View style={s.tryonCard}>
          <Text style={s.tryonSectionTitle}>Sonuç / Result</Text>
          <Image
            source={{ uri: `data:image/jpeg;base64,${tryonResult}` }}
            style={s.tryonResultImage}
          />
        </View>
      )}
    </ScrollView>
  );
}


// ── Main Wardrobe Screen ──────────────────────────────────────────────────────
export default function WardrobeScreen() {
  const { colors, t } = useSettings();
  const s = getStylesS(colors);
  const router = useRouter();

  const [activeTab, setActiveTab] = useState<"closet" | "tryon">("closet");
  const [items, setItems] = useState<WardrobeItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [byLabel, setByLabel] = useState<Record<string, number>>({});
  const [addVisible, setAddVisible] = useState(false);
  const [outfitVisible, setOutfitVisible] = useState(false);
  const [completeItemIds, setCompleteItemIds] = useState<string[]>([]);
  const [activeLabel, setActiveLabel] = useState<string | null>(null);
  const [detailItem, setDetailItem] = useState<WardrobeItem | null>(null);
  const [selectMode, setSelectMode] = useState(false);
  const [deleteMode, setDeleteMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);

  const toggleSelected = (id: string) =>
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  const exitSelectMode = () => {
    setSelectMode(false);
    setDeleteMode(false);
    setSelectedIds([]);
  };

  const recommendForSelection = () => {
    if (!selectedIds.length) return;
    setCompleteItemIds(selectedIds);
    setOutfitVisible(true);
  };

  const fetchItems = async (showSpinner = true) => {
    try {
      if (showSpinner) setLoading(true);
      const { data } = await wardrobeApi.list();
      setItems((prev) => mergeWardrobeItems(prev, data.items ?? []));
      setByLabel((prev) => {
        const nextByLabel = data.by_label ?? {};
        return sameByLabel(prev, nextByLabel) ? prev : nextByLabel;
      });
    } catch (err: any) {
      console.error("Wardrobe fetch error:", err);
    } finally {
      if (showSpinner) setLoading(false);
    }
  };

  useFocusEffect(useCallback(() => { fetchItems(); }, []));

  const hasPendingItems = items.some((item) => item.ai_status === "pending");

  useEffect(() => {
    if (!hasPendingItems) return;
    const timer = setInterval(() => fetchItems(false), 3000);
    return () => clearInterval(timer);
  }, [hasPendingItems]);

  const deleteItem = (item: WardrobeItem) => {
    Alert.alert(
      "Remove item",
      `Remove "${item.name}" from your wardrobe?`,
      [
        { text: "Cancel", style: "cancel" },
        {
          text: "Remove",
          style: "destructive",
          onPress: async () => {
            try {
              await wardrobeApi.deleteItem(item.id);
              fetchItems(false);
            } catch {
              Alert.alert("Error", "Could not remove item");
            }
          },
        },
      ]
    );
  };

  const filteredItems = activeLabel
    ? items.filter((i) => i.label === activeLabel)
    : items;

  const labels = Object.keys(byLabel).sort();

  const updateDetailItem = (updated: WardrobeItem) => {
    setDetailItem(updated);
    setItems((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
    fetchItems(false);
  };

  const recommendFromDetail = (item: WardrobeItem) => {
    setDetailItem(null);
    setCompleteItemIds([item.id]);
    setOutfitVisible(true);
  };

  return (
    <View style={s.container}>
      {/* Header */}
      <View style={s.header}>
        <View>
          <Text style={s.title}>{t("wardrobe")}</Text>
          <Text style={s.subtitle}>{items.length} {t("items")}</Text>
        </View>
        {deleteMode && (
          <TouchableOpacity style={[s.outfitBtn, s.outfitBtnActive]} onPress={() => setDeleteMode(false)}>
            <Text style={[s.outfitBtnText, { color: "#fff" }]}>Done</Text>
          </TouchableOpacity>
        )}
      </View>

      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        style={s.actionScroll}
        contentContainerStyle={s.actionRow}
      >
        <TouchableOpacity
          style={[s.outfitBtn, selectMode && s.outfitBtnActive]}
          onPress={() => (selectMode ? exitSelectMode() : (setDeleteMode(false), setSelectMode(true)))}
        >
          <Ionicons name={selectMode ? "close" : "checkmark-circle-outline"} size={16} color={selectMode ? "#fff" : colors.primary} />
          <Text style={[s.outfitBtnText, selectMode && { color: "#fff" }]}>{selectMode ? "İptal" : "Seç"}</Text>
        </TouchableOpacity>
        <TouchableOpacity style={s.outfitBtn} onPress={() => router.push("/saved")}>
          <Ionicons name="bookmark-outline" size={16} color={colors.primary} />
          <Text style={s.outfitBtnText}>Kaydedilenler</Text>
        </TouchableOpacity>
        <TouchableOpacity style={s.outfitBtn} onPress={() => router.push("/create-outfit")}>
          <Ionicons name="construct" size={16} color={colors.primary} />
          <Text style={s.outfitBtnText}>Oluştur</Text>
        </TouchableOpacity>
        <TouchableOpacity style={s.outfitBtn} onPress={() => { setCompleteItemIds([]); setOutfitVisible(true); }}>
          <Ionicons name="sparkles" size={16} color={colors.primary} />
          <Text style={s.outfitBtnText}>{t("get_outfit")}</Text>
        </TouchableOpacity>
      </ScrollView>

      {/* Segment Bar (Closet vs Try-On) */}
      <View style={s.segmentBar}>
        <TouchableOpacity
          style={[s.segmentBtn, activeTab === "closet" && s.segmentBtnActive]}
          onPress={() => setActiveTab("closet")}
        >
          <Text style={[s.segmentText, activeTab === "closet" && s.segmentTextActive]}>
            {t("wardrobe")}
          </Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={[s.segmentBtn, activeTab === "tryon" && s.segmentBtnActive]}
          onPress={() => setActiveTab("tryon")}
        >
          <Text style={[s.segmentText, activeTab === "tryon" && s.segmentTextActive]}>
            {t("try_on")}
          </Text>
        </TouchableOpacity>
      </View>

      {activeTab === "tryon" ? (
        <TryOnSection items={items} />
      ) : (
        <>
          {/* Label filter */}
          {labels.length > 0 && (
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              style={s.filterScroll}
              contentContainerStyle={{ paddingHorizontal: 16, gap: 8, paddingVertical: 8 }}
            >
              <TouchableOpacity
                style={[s.filterChip, activeLabel === null && s.filterChipActive]}
                onPress={() => setActiveLabel(null)}
              >
                <Text style={[s.filterChipText, activeLabel === null && s.filterChipTextActive]}>{t("all")}</Text>
              </TouchableOpacity>
              {labels.map((l) => (
                <TouchableOpacity
                  key={l}
                  style={[s.filterChip, activeLabel === l && s.filterChipActive]}
                  onPress={() => setActiveLabel(l === activeLabel ? null : l)}
                >
                  <Text style={[s.filterChipText, activeLabel === l && s.filterChipTextActive]}>
                    {l} ({byLabel[l]})
                  </Text>
                </TouchableOpacity>
              ))}
            </ScrollView>
          )}

          {/* Grid */}
          {loading ? (
            <View style={s.center}>
              <ActivityIndicator size="large" color={colors.primary} />
            </View>
          ) : filteredItems.length === 0 ? (
            <View style={s.empty}>
              <Ionicons name="shirt-outline" size={72} color={colors.border} />
              <Text style={s.emptyTitle}>Dolabınız Boş</Text>
              <Text style={s.emptySub}>Kıyafet ekleyerek yapay zeka kombin önerilerini almaya başlayın</Text>
              <TouchableOpacity style={s.addFirstBtn} onPress={() => setAddVisible(true)}>
                <Text style={s.addFirstText}>İlk Parçayı Ekle</Text>
              </TouchableOpacity>
            </View>
          ) : (
            <FlatList
              data={filteredItems}
              keyExtractor={(i) => i.id}
              numColumns={3}
              contentContainerStyle={{ padding: 16, gap: 8 }}
              columnWrapperStyle={{ gap: 8 }}
              renderItem={({ item }) => {
                const thumbUrl = normalizeMediaUrl(item.display_image_url || item.thumbnail_url || item.image_url);
                const pending = item.ai_status === "pending";
                const ready = !pending && (item.ai_status === "completed" || item.has_embedding || !!item.style_tags?.length);
                const primaryStyleTag = item.style_tags?.[0]?.replace(/_/g, " ");
                const visibleColors = (item.dominant_colors ?? []).filter(Boolean).slice(0, 3);
                const selected = selectedIds.includes(item.id);
                return (
                  <TouchableOpacity
                    style={[
                      s.itemCard,
                      selectMode && selected && s.itemCardSelected,
                      deleteMode && s.itemCardDeleteMode,
                    ]}
                    onPress={() => (deleteMode ? undefined : selectMode ? toggleSelected(item.id) : setDetailItem(item))}
                    onLongPress={() => {
                      if (!selectMode) setDeleteMode(true);
                    }}
                    activeOpacity={0.85}
                  >
                    <View style={s.itemImageWrap}>
                      {deleteMode && (
                        <TouchableOpacity style={s.deleteBadge} onPress={() => deleteItem(item)} hitSlop={8}>
                          <Ionicons name="remove" size={16} color="#fff" />
                        </TouchableOpacity>
                      )}
                      {selectMode && (
                        <View style={[s.selectBadge, selected && s.selectBadgeActive]}>
                          <Ionicons name={selected ? "checkmark" : "ellipse-outline"} size={14} color={selected ? "#fff" : colors.textMuted} />
                        </View>
                      )}
                      <Image
                        source={{ uri: thumbUrl ?? undefined }}
                        style={s.itemImage}
                        resizeMode="cover"
                      />
                      {pending ? (
                        <View style={s.itemStatusBadge}>
                          <ActivityIndicator size="small" color={colors.primary} />
                          <Text style={s.itemStatusText}>Analiz</Text>
                        </View>
                      ) : ready ? (
                        <View style={[s.itemStatusBadge, s.itemStatusBadgeReady]}>
                          <Ionicons name="sparkles" size={11} color={colors.success} />
                          <Text style={[s.itemStatusText, s.itemStatusTextReady]}>AI</Text>
                        </View>
                      ) : null}
                      {pending && (
                        <View style={s.itemProgressTrack}>
                          <View style={s.itemProgressFill} />
                        </View>
                      )}
                    </View>
                    <View style={s.itemInfo}>
                      <View style={s.itemMetaRow}>
                        <Text style={s.itemLabel} numberOfLines={1}>{item.label}</Text>
                        {visibleColors.length > 0 && (
                          <View style={s.colorDots}>
                            {visibleColors.map((c, i) => (
                              <View key={i} style={[s.colorDot, { backgroundColor: c }]} />
                            ))}
                          </View>
                        )}
                      </View>
                      <Text style={s.itemName} numberOfLines={2}>{item.name}</Text>
                      {pending && (
                        <View style={s.aiPendingBox}>
                          <Text style={s.aiPendingText}>AI bilgileri hazirlaniyor</Text>
                        </View>
                      )}
                      {!!primaryStyleTag && (
                        <View style={s.tagRow}>
                          <Text style={s.aiTagText} numberOfLines={1}>
                            AI {primaryStyleTag}
                          </Text>
                        </View>
                      )}
                    </View>
                  </TouchableOpacity>
                );
              }}
            />
          )}

          {/* Selection action bar */}
          {selectMode && (
            <View style={s.selectionBar}>
              <Text style={s.selectionBarText}>
                {selectedIds.length ? `${selectedIds.length} parça seçildi` : "Parçaları seç"}
              </Text>
              <TouchableOpacity
                style={[s.selectionBarBtn, !selectedIds.length && { opacity: 0.5 }]}
                disabled={!selectedIds.length}
                onPress={recommendForSelection}
              >
                <Ionicons name="sparkles" size={15} color="#fff" />
                <Text style={s.selectionBarBtnText}>Öneri Al</Text>
              </TouchableOpacity>
            </View>
          )}

          {/* FAB */}
          {!selectMode && (
            <TouchableOpacity style={s.fab} onPress={() => setAddVisible(true)}>
              <Ionicons name="add" size={28} color="#fff" />
            </TouchableOpacity>
          )}
        </>
      )}

      <AddItemModal
        visible={addVisible}
        onClose={() => setAddVisible(false)}
        onAdded={() => fetchItems(false)}
      />
      <ItemDetailModal
        item={detailItem}
        visible={!!detailItem}
        onClose={() => setDetailItem(null)}
        onUpdated={updateDetailItem}
        onRecommend={recommendFromDetail}
      />
      <OutfitModal
        visible={outfitVisible}
        onClose={() => setOutfitVisible(false)}
        items={items}
        completeItemIds={completeItemIds}
      />
    </View>
  );
}

// ── Styles Creators ───────────────────────────────────────────────────────────
const getStylesS = (colors: any) =>
  StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.bg },
    header: {
      paddingTop: 52,
      paddingHorizontal: 20,
      paddingBottom: 14,
      backgroundColor: colors.surface,
      borderBottomWidth: 1,
      borderBottomColor: colors.border,
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
    },
    actionScroll: {
      flexGrow: 0,
      flexShrink: 0,
      backgroundColor: colors.surface,
      borderBottomWidth: 1,
      borderBottomColor: colors.border,
    },
    actionRow: {
      paddingHorizontal: 16,
      paddingVertical: 10,
      gap: 8,
      alignItems: "center",
    },
    title: { color: colors.text, fontWeight: "800", fontSize: 24 },
    subtitle: { color: colors.textMuted, fontSize: 13, marginTop: 2 },
    outfitBtn: {
      flexDirection: "row",
      alignItems: "center",
      gap: 6,
      borderWidth: 1,
      borderColor: colors.primary,
      borderRadius: 20,
      paddingHorizontal: 14,
      paddingVertical: 8,
      backgroundColor: colorWithAlpha(colors.primary, 0.08),
    },
    outfitBtnText: { color: colors.primary, fontWeight: "700", fontSize: 14 },
    outfitBtnActive: { backgroundColor: colors.primary, borderColor: colors.primary },
    itemCardSelected: { borderColor: colors.primary, borderWidth: 2 },
    itemCardDeleteMode: {
      transform: [{ rotate: "-1.5deg" }],
      borderColor: colorWithAlpha(colors.danger, 0.65),
    },
    deleteBadge: {
      position: "absolute",
      top: 6,
      right: 6,
      zIndex: 4,
      width: 24,
      height: 24,
      borderRadius: 12,
      backgroundColor: colors.danger,
      alignItems: "center",
      justifyContent: "center",
      borderWidth: 2,
      borderColor: "#fff",
    },
    selectBadge: {
      position: "absolute",
      top: 6,
      left: 6,
      zIndex: 2,
      width: 22,
      height: 22,
      borderRadius: 11,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: colorWithAlpha(colors.surface, 0.9),
      borderWidth: 1,
      borderColor: colorWithAlpha(colors.border, 0.8),
    },
    selectBadgeActive: { backgroundColor: colors.primary, borderColor: colors.primary },
    selectionBar: {
      position: "absolute",
      left: 16,
      right: 16,
      bottom: 20,
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      backgroundColor: colors.surface,
      borderRadius: 16,
      borderWidth: 1,
      borderColor: colors.border,
      paddingHorizontal: 16,
      paddingVertical: 12,
      shadowColor: "#000",
      shadowOffset: { width: 0, height: 4 },
      shadowOpacity: 0.3,
      shadowRadius: 8,
      elevation: 8,
    },
    selectionBarText: { color: colors.text, fontWeight: "700", fontSize: 14 },
    selectionBarBtn: {
      flexDirection: "row",
      alignItems: "center",
      gap: 6,
      backgroundColor: colors.primary,
      borderRadius: 999,
      paddingHorizontal: 16,
      paddingVertical: 9,
    },
    selectionBarBtnText: { color: "#fff", fontWeight: "800", fontSize: 13 },
    filterScroll: { height: 52, flexGrow: 0, flexShrink: 0, backgroundColor: colors.surface, borderBottomWidth: 1, borderBottomColor: colors.border },
    filterChip: {
      paddingHorizontal: 12,
      paddingVertical: 6,
      borderRadius: 16,
      backgroundColor: colors.card,
      borderWidth: 1,
      borderColor: colors.border,
    },
    filterChipActive: { backgroundColor: colorWithAlpha(colors.primary, 0.12), borderColor: colors.primary },
    filterChipText: { color: colors.textMuted, fontSize: 12, fontWeight: "600" },
    filterChipTextActive: { color: colors.primary },
    center: { flex: 1, alignItems: "center", justifyContent: "center" },
    empty: { flex: 1, alignItems: "center", justifyContent: "center", padding: 32 },
    emptyTitle: { color: colors.text, fontSize: 20, fontWeight: "800", marginTop: 20 },
    emptySub: { color: colors.textMuted, fontSize: 14, textAlign: "center", marginTop: 6 },
    addFirstBtn: {
      marginTop: 24, backgroundColor: colors.primary,
      paddingHorizontal: 28, paddingVertical: 14, borderRadius: 10,
    },
    addFirstText: { color: "#fff", fontWeight: "700", fontSize: 16 },
    itemCard: {
      width: ITEM_SIZE,
      backgroundColor: colors.surface,
      borderRadius: 8,
      overflow: "hidden",
      borderWidth: 1,
      borderColor: colors.border,
    },
    itemImageWrap: {
      width: ITEM_SIZE,
      height: ITEM_SIZE * 1.18,
      backgroundColor: colors.card,
      position: "relative",
      overflow: "hidden",
    },
    itemImage: {
      width: "100%",
      height: "100%",
    },
    itemStatusBadge: {
      position: "absolute",
      top: 6,
      right: 6,
      minHeight: 22,
      flexDirection: "row",
      alignItems: "center",
      gap: 4,
      borderRadius: 999,
      paddingHorizontal: 7,
      backgroundColor: colorWithAlpha(colors.surface, 0.9),
      borderWidth: 1,
      borderColor: colorWithAlpha(colors.border, 0.8),
    },
    itemStatusBadgeReady: {
      backgroundColor: colorWithAlpha(colors.success, 0.16),
      borderColor: colorWithAlpha(colors.success, 0.42),
    },
    itemStatusText: { color: colors.primary, fontSize: 9, fontWeight: "800" },
    itemStatusTextReady: { color: colors.success },
    itemProgressTrack: {
      position: "absolute",
      left: 0,
      right: 0,
      bottom: 0,
      height: 4,
      overflow: "hidden",
      backgroundColor: colorWithAlpha(colors.surface, 0.64),
    },
    itemProgressFill: {
      width: "64%",
      height: "100%",
      borderRadius: 999,
      backgroundColor: colors.primary,
    },
    itemInfo: { minHeight: 80, padding: 8 },
    itemMetaRow: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 4 },
    itemLabel: { flexShrink: 1, color: colors.primary, fontSize: 10, fontWeight: "800", textTransform: "uppercase" },
    itemName: { color: colors.text, fontSize: 12, lineHeight: 15, fontWeight: "700", marginTop: 4 },
    aiPendingBox: { marginTop: 6 },
    aiPendingText: { color: colors.textMuted, fontSize: 9, fontWeight: "800" },
    tagRow: { alignSelf: "flex-start", marginTop: 6, backgroundColor: colorWithAlpha(colors.success, 0.14), borderRadius: 6, paddingHorizontal: 5, paddingVertical: 2 },
    aiTagText: { color: colors.success, fontSize: 9, fontWeight: "800" },
    colorDots: { flexDirection: "row", gap: 3, flexShrink: 0 },
    colorDot: { width: 8, height: 8, borderRadius: 4, borderWidth: 1, borderColor: colors.border },
    fab: {
      position: "absolute",
      bottom: 24,
      right: 20,
      width: 56,
      height: 56,
      borderRadius: 28,
      backgroundColor: colors.primary,
      alignItems: "center",
      justifyContent: "center",
      shadowColor: colors.primary,
      shadowOffset: { width: 0, height: 4 },
      shadowOpacity: 0.4,
      shadowRadius: 8,
      elevation: 8,
    },
    // Segment Bar Styles
    segmentBar: {
      flexDirection: "row",
      marginHorizontal: 16,
      marginVertical: 12,
      backgroundColor: colors.surface,
      borderRadius: 12,
      borderWidth: 1,
      borderColor: colors.border,
      overflow: "hidden",
    },
    segmentBtn: {
      flex: 1,
      paddingVertical: 12,
      alignItems: "center",
    },
    segmentBtnActive: {
      backgroundColor: colors.primary,
    },
    segmentText: {
      color: colors.textMuted,
      fontWeight: "600",
      fontSize: 14,
    },
    segmentTextActive: {
      color: "#fff",
      fontWeight: "700",
    },
    tryonSourceBar: {
      flexDirection: "row",
      backgroundColor: colors.surface,
      borderRadius: 12,
      borderWidth: 1,
      borderColor: colors.border,
      overflow: "hidden",
      marginBottom: 8,
    },
    tryonSourceBtn: {
      flex: 1,
      paddingVertical: 12,
      alignItems: "center",
    },
    tryonSourceBtnActive: {
      backgroundColor: colors.primary,
    },
    tryonSourceText: {
      color: colors.textMuted,
      fontWeight: "600",
      fontSize: 14,
    },
    tryonSourceTextActive: {
      color: "#fff",
      fontWeight: "700",
    },
    tryonCategoryBar: {
      flexDirection: "column",
      gap: 8,
    },
    tryonCategoryBtn: {
      backgroundColor: colors.card,
      borderRadius: 10,
      borderWidth: 1,
      borderColor: colors.border,
      paddingVertical: 12,
      paddingHorizontal: 16,
      alignItems: "center",
    },
    tryonCategoryBtnActive: {
      borderColor: colors.primary,
      backgroundColor: colorWithAlpha(colors.primary, 0.08),
    },
    tryonCategoryText: {
      color: colors.textMuted,
      fontWeight: "600",
      fontSize: 13,
    },
    tryonCategoryTextActive: {
      color: colors.primary,
      fontWeight: "700",
    },
    // TryOn UI Styles
    tryonCard: {
      backgroundColor: colors.surface,
      borderRadius: 14,
      borderWidth: 1,
      borderColor: colors.border,
      padding: 16,
      marginBottom: 8,
    },
    tryonSectionTitle: {
      color: colors.text,
      fontWeight: "700",
      fontSize: 15,
      marginBottom: 10,
    },
    tryonMutedText: {
      color: colors.textMuted,
      fontSize: 13,
    },
    tryonItemCard: {
      width: 80,
      backgroundColor: colors.card,
      borderRadius: 10,
      borderWidth: 1,
      borderColor: colors.border,
      padding: 6,
      alignItems: "center",
      marginRight: 8,
    },
    tryonItemCardActive: {
      borderColor: colors.primary,
      backgroundColor: colorWithAlpha(colors.primary, 0.08),
    },
    tryonItemThumb: {
      width: 68,
      height: 76,
      borderRadius: 6,
      backgroundColor: colors.card,
      marginBottom: 4,
    },
    tryonItemLabel: {
      color: colors.text,
      fontSize: 10,
      fontWeight: "600",
    },
    tryonPhotoBtn: {
      flex: 1,
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "center",
      gap: 6,
      backgroundColor: colors.primary,
      borderRadius: 10,
      paddingVertical: 12,
    },
    tryonPhotoBtnText: {
      color: "#fff",
      fontWeight: "700",
      fontSize: 13,
    },
    tryonSelectedImage: {
      width: "100%",
      aspectRatio: 0.75,
      borderRadius: 10,
      backgroundColor: colors.card,
      marginTop: 8,
    },
    tryonSelectedPlaceholder: {
      height: 180,
      alignItems: "center",
      justifyContent: "center",
      borderWidth: 1.5,
      borderStyle: "dashed",
      borderColor: colors.border,
      borderRadius: 10,
      gap: 8,
      marginTop: 8,
    },
    tryonActionBtn: {
      width: "100%",
      backgroundColor: colors.primary,
      borderRadius: 25,
      paddingVertical: 14,
      alignItems: "center",
      shadowColor: colors.primary,
      shadowOffset: { width: 0, height: 4 },
      shadowOpacity: 0.3,
      shadowRadius: 6,
      elevation: 4,
    },
    tryonActionBtnText: {
      color: "#fff",
      fontWeight: "800",
      fontSize: 15,
    },
    triesLeftText: {
      color: colors.textMuted,
      fontSize: 12,
      fontWeight: "600",
    },
    tryonResultImage: {
      width: "100%",
      aspectRatio: 0.75,
      borderRadius: 10,
      backgroundColor: colors.card,
      marginTop: 8,
    },
  });

const getStylesM = (colors: any) =>
  StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.bg },
    header: {
      flexDirection: "row", alignItems: "center", justifyContent: "space-between",
      paddingTop: 16, paddingHorizontal: 20, paddingBottom: 16,
      borderBottomWidth: 1, borderBottomColor: colors.border,
    },
    title: { color: colors.text, fontWeight: "800", fontSize: 20 },
    imagePicker: { margin: 16, height: 220, borderRadius: 14, overflow: "hidden", backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border },
    previewImage: { width: "100%", height: "100%" },
    imagePlaceholder: { flex: 1, alignItems: "center", justifyContent: "center", gap: 8 },
    placeholderText: { color: colors.textMuted, fontSize: 14 },
    btnRow: { flexDirection: "row", gap: 12, paddingHorizontal: 16, marginBottom: 8 },
    secondaryBtn: {
      flex: 1, flexDirection: "row", alignItems: "center", justifyContent: "center",
      gap: 6, borderWidth: 1, borderColor: colors.primary, borderRadius: 10,
      paddingVertical: 12, backgroundColor: colorWithAlpha(colors.primary, 0.06),
    },
    secondaryBtnText: { color: colors.primary, fontWeight: "700" },
    segmentBox: {
      marginHorizontal: 16,
      marginBottom: 12,
      padding: 12,
      borderRadius: 14,
      borderWidth: 1,
      borderColor: colors.border,
      backgroundColor: colors.surface,
    },
    segmentHeader: { flexDirection: "row", alignItems: "center", gap: 8, marginBottom: 6 },
    segmentTitle: { color: colors.text, fontSize: 14, fontWeight: "900" },
    segmentText: { color: colors.textMuted, fontSize: 12, lineHeight: 17, fontWeight: "600" },
    segmentLoading: { alignItems: "center", justifyContent: "center", gap: 8, paddingVertical: 14 },
    segmentPreview: {
      width: "100%",
      height: 220,
      resizeMode: "contain",
      borderRadius: 12,
      backgroundColor: colors.card,
      marginTop: 10,
    },
    segmentWarning: { color: colors.warning ?? "#f59e0b", fontSize: 12, fontWeight: "700", marginTop: 8 },
    segmentActions: { flexDirection: "row", gap: 10, marginTop: 10 },
    segmentApproved: { backgroundColor: colors.primary, borderColor: colors.primary },
    segmentPreviewBtn: {
      marginTop: 12,
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "center",
      gap: 8,
      backgroundColor: colors.primary,
      borderRadius: 12,
      paddingVertical: 12,
    },
    segmentPreviewBtnText: { color: "#fff", fontWeight: "900" },
    aiInfoBox: {
      flexDirection: "row",
      alignItems: "center",
      gap: 10,
      marginHorizontal: 16,
      marginTop: 14,
      padding: 12,
      borderRadius: 12,
      borderWidth: 1,
      borderColor: colors.border,
      backgroundColor: colors.surface,
    },
    aiInfoText: { color: colors.textMuted, flex: 1, fontSize: 13, lineHeight: 18, fontWeight: "600" },
    submitBtn: {
      margin: 16, backgroundColor: colors.primary, borderRadius: 10, padding: 16, alignItems: "center",
    },
    uploadingRow: { flexDirection: "row", alignItems: "center", gap: 10 },
    uploadingText: { color: "#fff", fontWeight: "700", fontSize: 14 },
    submitBtnText: { color: "#fff", fontWeight: "700", fontSize: 16 },
  });
