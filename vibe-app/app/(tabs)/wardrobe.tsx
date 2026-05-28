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
import { useFocusEffect } from "expo-router";
import { COLORS, normalizeMediaUrl } from "../../src/constants/config";
import { wardrobeApi } from "../../src/services/api";

const { width: W } = Dimensions.get("window");
const ITEM_SIZE = (W - 48) / 3;

const LABELS = [
  "top", "pants", "skirt", "dress", "coat", "jacket",
  "belt", "bag", "hat", "glasses", "scarf", "feet", "shorts", "jewelry",
] as const;

type WardrobeItem = {
  id: string;
  label: string;
  name: string;
  image_url: string;
  thumbnail_url: string;
  dominant_colors: string[];
};

type OutfitSuggestion = {
  outfit_hash: string;
  style: string;
  items: { id: string; label: string; name: string; image_url: string }[];
  template: string[];
  style_match_score: number;
  integrity_score: number;
  combined_score: number;
};

// taxonomy: core items shown large in column, accessories shown small on side
const CORE_LABELS = new Set(["top", "pants", "skirt", "dress", "shorts", "coat", "jacket"]);
const ACCS_LABELS = new Set(["bag", "belt", "hat", "glasses", "scarf", "jewelry", "feet"]);

const STYLE_EMOJI: Record<string, string> = {
  dark_academia: "📚", streetwear: "🛹", minimalist: "⬜", old_money: "🎩",
  coquette: "🎀", cottagecore: "🌿", bohemian: "🌸", preppy: "🎾",
  athleisure: "💪", gorpcore: "🏔️", balletcore: "🩰", biker: "🏍️",
};

const styleLabel = (s: string) =>
  s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());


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
  const [imageUri, setImageUri] = useState<string | null>(null);
  const [label, setLabel] = useState<string>("top");
  const [name, setName] = useState("");
  const [uploading, setUploading] = useState(false);

  const pickImage = async () => {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) return Alert.alert("Permission denied");
    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: "images",
      allowsEditing: true,
      aspect: [3, 4],
      quality: 0.85,
    });
    if (!result.canceled && result.assets[0]) setImageUri(result.assets[0].uri);
  };

  const takePhoto = async () => {
    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) return Alert.alert("Camera permission denied");
    const result = await ImagePicker.launchCameraAsync({
      allowsEditing: true,
      aspect: [3, 4],
      quality: 0.85,
    });
    if (!result.canceled && result.assets[0]) setImageUri(result.assets[0].uri);
  };

  const submit = async () => {
    if (!imageUri) return Alert.alert("Pick an image first");
    try {
      setUploading(true);
      const formData = new FormData();
      const filename = imageUri.split("/").pop() ?? "item.jpg";
      const ext = filename.split(".").pop() ?? "jpg";
      formData.append("image", { uri: imageUri, name: filename, type: `image/${ext === "jpg" ? "jpeg" : ext}` } as any);
      formData.append("label", label);
      formData.append("name", name || `${label.charAt(0).toUpperCase()}${label.slice(1)}`);
      await wardrobeApi.addItem(formData);
      setImageUri(null);
      setName("");
      setLabel("top");
      onAdded();
      onClose();
    } catch (err: any) {
      Alert.alert("Upload failed", err.response?.data?.detail ?? "Something went wrong");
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
            <Ionicons name="close" size={26} color={COLORS.text} />
          </TouchableOpacity>
        </View>

        <ScrollView contentContainerStyle={{ paddingBottom: 40 }}>
          {/* Image picker */}
          <TouchableOpacity style={m.imagePicker} onPress={pickImage}>
            {imageUri ? (
              <Image source={{ uri: imageUri }} style={m.previewImage} />
            ) : (
              <View style={m.imagePlaceholder}>
                <Ionicons name="image-outline" size={48} color={COLORS.textMuted} />
                <Text style={m.placeholderText}>Tap to pick photo</Text>
              </View>
            )}
          </TouchableOpacity>

          <View style={m.btnRow}>
            <TouchableOpacity style={m.secondaryBtn} onPress={pickImage}>
              <Ionicons name="images-outline" size={18} color={COLORS.primary} />
              <Text style={m.secondaryBtnText}>Gallery</Text>
            </TouchableOpacity>
            <TouchableOpacity style={m.secondaryBtn} onPress={takePhoto}>
              <Ionicons name="camera-outline" size={18} color={COLORS.primary} />
              <Text style={m.secondaryBtnText}>Camera</Text>
            </TouchableOpacity>
          </View>

          {/* Category */}
          <Text style={m.sectionLabel}>Category</Text>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={m.chipScroll}>
            {LABELS.map((l) => (
              <TouchableOpacity
                key={l}
                style={[m.chip, label === l && m.chipActive]}
                onPress={() => setLabel(l)}
              >
                <Text style={[m.chipText, label === l && m.chipTextActive]}>{l}</Text>
              </TouchableOpacity>
            ))}
          </ScrollView>

          {/* Name */}
          <Text style={m.sectionLabel}>Name (optional)</Text>
          <TextInput
            style={m.input}
            placeholder={`e.g. Black Leather Jacket`}
            placeholderTextColor={COLORS.textMuted}
            value={name}
            onChangeText={setName}
            maxLength={80}
          />

          <TouchableOpacity
            style={[m.submitBtn, (!imageUri || uploading) && { opacity: 0.5 }]}
            onPress={submit}
            disabled={!imageUri || uploading}
          >
            {uploading ? (
              <ActivityIndicator color="#fff" />
            ) : (
              <Text style={m.submitBtnText}>Add to wardrobe</Text>
            )}
          </TouchableOpacity>
        </ScrollView>
      </View>
    </Modal>
  );
}

// ── Outfit Suggestion Modal ───────────────────────────────────────────────────
function OutfitModal({
  visible,
  onClose,
  items,
  completeItemId,
}: {
  visible: boolean;
  onClose: () => void;
  items: WardrobeItem[];
  completeItemId?: string;
}) {
  const [suggestions, setSuggestions] = useState<OutfitSuggestion[]>([]);
  const [idx, setIdx] = useState(0);
  const [loading, setLoading] = useState(false);
  const [reacting, setReacting] = useState(false);

  // Load on open
  useEffect(() => {
    if (!visible) return;
    setIdx(0);
    setSuggestions([]);
    setLoading(true);
    const req = completeItemId 
      ? wardrobeApi.complete(completeItemId, 2)
      : wardrobeApi.suggest(2);
      
    req.then(({ data }) => setSuggestions(data.suggestions ?? []))
      .catch(() => Alert.alert("Hata", "Outfit önerileri alınamadı"))
      .finally(() => setLoading(false));
  }, [visible, completeItemId]);

  const current = suggestions[idx];
  const hasMore = idx < suggestions.length - 1;

  const react = async (reaction: "saved" | "rejected") => {
    if (!current || reacting) return;
    setReacting(true);
    try {
      await wardrobeApi.react(
        current.outfit_hash,
        reaction,
        current.items.map((i) => i.id).join(","),
        current.style,
        current.combined_score,
      );
    } catch {}
    setReacting(false);
    if (hasMore) {
      setIdx((p) => p + 1);
    } else {
      Alert.alert("Bitti!", "Tüm öneri kartları görüldü.", [{ text: "Kapat", onPress: onClose }]);
    }
  };

  // Taxonomy layout helpers
  const coreItems = current?.items.filter((i) => CORE_LABELS.has(i.label)) ?? [];
  const accsItems = current?.items.filter((i) => ACCS_LABELS.has(i.label)) ?? [];

  const thumbUrl = (url: string) => {
    const full = items.find((i) => i.image_url === url);
    return normalizeMediaUrl(full?.thumbnail_url ?? url);
  };

  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet">
      <View style={o.container}>
        {/* Header */}
        <View style={o.header}>
          <Text style={o.title}>✨ Outfit Önerisi</Text>
          <TouchableOpacity onPress={onClose}>
            <Ionicons name="close" size={26} color={COLORS.text} />
          </TouchableOpacity>
        </View>

        {items.length < 3 ? (
          <View style={o.notice}>
            <Ionicons name="information-circle-outline" size={24} color={COLORS.textMuted} />
            <Text style={o.noticeText}>
              En az 3 parça ekle (üst, alt, ayakkabı) — AI kombinini önerecek.
            </Text>
          </View>
        ) : loading ? (
          <View style={o.loadingWrap}>
            <ActivityIndicator color={COLORS.primary} size="large" />
            <Text style={o.loadingText}>Kombinler hesaplanıyor…</Text>
          </View>
        ) : !current ? (
          <View style={o.notice}>
            <Text style={o.noticeText}>Öneri bulunamadı.</Text>
          </View>
        ) : (
          <ScrollView contentContainerStyle={{ paddingBottom: 32 }}>
            {/* Style badge + progress */}
            <View style={o.styleRow}>
              <View style={o.styleBadge}>
                <Text style={o.styleEmoji}>{STYLE_EMOJI[current.style] ?? "🎨"}</Text>
                <Text style={o.styleText}>{styleLabel(current.style)}</Text>
              </View>
              <Text style={o.progress}>{idx + 1} / {suggestions.length}</Text>
            </View>

            {/* Score bar */}
            <View style={o.scoreBar}>
              <View style={[o.scoreBarFill, { width: `${Math.round(current.combined_score * 100)}%` as any }]} />
            </View>
            <Text style={o.scoreLabel}>
              Uyum {Math.round(current.combined_score * 100)}% · Style {Math.round(current.style_match_score * 100)}% · Bütünlük {Math.round(current.integrity_score * 100)}%
            </Text>

            {/* Taxonomy layout */}
            <View style={o.taxonomyRow}>
              {/* Core items — stacked vertically */}
              <View style={o.coreCol}>
                {coreItems.map((item) => (
                  <View key={item.id} style={o.coreItem}>
                    <Image source={{ uri: thumbUrl(item.image_url) ?? undefined }} style={o.coreThumb} />
                    <Text style={o.itemLabel}>{item.label}</Text>
                    <Text style={o.itemName} numberOfLines={1}>{item.name}</Text>
                  </View>
                ))}
              </View>

              {/* Accessories — stacked on right */}
              {accsItems.length > 0 && (
                <View style={o.accsCol}>
                  {accsItems.map((item) => (
                    <View key={item.id} style={o.accsItem}>
                      <Image source={{ uri: thumbUrl(item.image_url) ?? undefined }} style={o.accsThumb} />
                      <Text style={o.accsLabel}>{item.label}</Text>
                    </View>
                  ))}
                </View>
              )}
            </View>

            {/* Save / Skip buttons */}
            <View style={o.actionRow}>
              <TouchableOpacity
                style={[o.actionBtn, o.rejectBtn]}
                onPress={() => react("rejected")}
                disabled={reacting}
              >
                <Ionicons name="close-circle" size={28} color="#ef4444" />
                <Text style={[o.actionText, { color: "#ef4444" }]}>Geç</Text>
              </TouchableOpacity>

              <TouchableOpacity
                style={[o.actionBtn, o.saveBtn]}
                onPress={() => react("saved")}
                disabled={reacting}
              >
                <Ionicons name="heart" size={28} color={COLORS.primary} />
                <Text style={[o.actionText, { color: COLORS.primary }]}>Kaydet</Text>
              </TouchableOpacity>
            </View>
          </ScrollView>
        )}
      </View>
    </Modal>
  );
}

// ── Main Wardrobe Screen ──────────────────────────────────────────────────────
export default function WardrobeScreen() {
  const [items, setItems] = useState<WardrobeItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [byLabel, setByLabel] = useState<Record<string, number>>({});
  const [addVisible, setAddVisible] = useState(false);
  const [outfitVisible, setOutfitVisible] = useState(false);
  const [completeItemId, setCompleteItemId] = useState<string | undefined>();
  const [activeLabel, setActiveLabel] = useState<string | null>(null);

  const fetchItems = async () => {
    try {
      setLoading(true);
      const { data } = await wardrobeApi.list();
      setItems(data.items);
      setByLabel(data.by_label);
    } catch (err: any) {
      console.error("Wardrobe fetch error:", err);
    } finally {
      setLoading(false);
    }
  };

  useFocusEffect(useCallback(() => { fetchItems(); }, []));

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
              fetchItems();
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

  return (
    <View style={s.container}>
      {/* Header */}
      <View style={s.header}>
        <View>
          <Text style={s.title}>Wardrobe</Text>
          <Text style={s.subtitle}>{items.length} items</Text>
        </View>
        <TouchableOpacity style={s.outfitBtn} onPress={() => { setCompleteItemId(undefined); setOutfitVisible(true); }}>
          <Ionicons name="sparkles" size={16} color={COLORS.primary} />
          <Text style={s.outfitBtnText}>Get outfit</Text>
        </TouchableOpacity>
      </View>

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
            <Text style={[s.filterChipText, activeLabel === null && s.filterChipTextActive]}>All</Text>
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
          <ActivityIndicator size="large" color={COLORS.primary} />
        </View>
      ) : filteredItems.length === 0 ? (
        <View style={s.empty}>
          <Ionicons name="shirt-outline" size={72} color={COLORS.border} />
          <Text style={s.emptyTitle}>Your wardrobe is empty</Text>
          <Text style={s.emptySub}>Add clothing items to get AI outfit suggestions</Text>
          <TouchableOpacity style={s.addFirstBtn} onPress={() => setAddVisible(true)}>
            <Text style={s.addFirstText}>Add first item</Text>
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
            const thumbUrl = normalizeMediaUrl(item.thumbnail_url);
            return (
              <TouchableOpacity
                style={s.itemCard}
                onPress={() => { setCompleteItemId(item.id); setOutfitVisible(true); }}
                onLongPress={() => deleteItem(item)}
                activeOpacity={0.85}
              >
                <Image
                  source={{ uri: thumbUrl ?? undefined }}
                  style={s.itemImage}
                />
                <View style={s.itemInfo}>
                  <Text style={s.itemLabel}>{item.label}</Text>
                  <Text style={s.itemName} numberOfLines={1}>{item.name}</Text>
                  {item.dominant_colors?.length > 1 && (
                    <View style={s.colorDots}>
                      {item.dominant_colors.slice(1, 3).map((c, i) => (
                        <View key={i} style={[s.colorDot, { backgroundColor: c }]} />
                      ))}
                    </View>
                  )}
                </View>
              </TouchableOpacity>
            );
          }}
        />
      )}

      {/* FAB */}
      <TouchableOpacity style={s.fab} onPress={() => setAddVisible(true)}>
        <Ionicons name="add" size={28} color="#fff" />
      </TouchableOpacity>

      <AddItemModal
        visible={addVisible}
        onClose={() => setAddVisible(false)}
        onAdded={fetchItems}
      />
      <OutfitModal
        visible={outfitVisible}
        onClose={() => setOutfitVisible(false)}
        items={items}
        completeItemId={completeItemId}
      />
    </View>
  );
}

// ── Styles ────────────────────────────────────────────────────────────────────
const s = StyleSheet.create({
  container: { flex: 1, backgroundColor: COLORS.bg },
  header: {
    paddingTop: 52,
    paddingHorizontal: 20,
    paddingBottom: 14,
    backgroundColor: COLORS.surface,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.border,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  title: { color: COLORS.text, fontWeight: "800", fontSize: 24 },
  subtitle: { color: COLORS.textMuted, fontSize: 13, marginTop: 2 },
  outfitBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    borderWidth: 1,
    borderColor: COLORS.primary,
    borderRadius: 20,
    paddingHorizontal: 14,
    paddingVertical: 8,
    backgroundColor: "rgba(168,85,247,0.08)",
  },
  outfitBtnText: { color: COLORS.primary, fontWeight: "700", fontSize: 14 },
  filterScroll: { maxHeight: 52, backgroundColor: COLORS.surface, borderBottomWidth: 1, borderBottomColor: COLORS.border },
  filterChip: {
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 16,
    backgroundColor: COLORS.card,
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  filterChipActive: { backgroundColor: "rgba(168,85,247,0.12)", borderColor: COLORS.primary },
  filterChipText: { color: COLORS.textMuted, fontSize: 12, fontWeight: "600" },
  filterChipTextActive: { color: COLORS.primary },
  center: { flex: 1, alignItems: "center", justifyContent: "center" },
  empty: { flex: 1, alignItems: "center", justifyContent: "center", padding: 32 },
  emptyTitle: { color: COLORS.text, fontSize: 20, fontWeight: "800", marginTop: 20 },
  emptySub: { color: COLORS.textMuted, fontSize: 14, textAlign: "center", marginTop: 6 },
  addFirstBtn: {
    marginTop: 24, backgroundColor: COLORS.primary,
    paddingHorizontal: 28, paddingVertical: 14, borderRadius: 10,
  },
  addFirstText: { color: "#fff", fontWeight: "700", fontSize: 16 },
  itemCard: {
    width: ITEM_SIZE,
    backgroundColor: COLORS.surface,
    borderRadius: 12,
    overflow: "hidden",
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  itemImage: {
    width: ITEM_SIZE,
    height: ITEM_SIZE * 1.1,
    backgroundColor: COLORS.card,
  },
  itemInfo: { padding: 6 },
  itemLabel: { color: COLORS.primary, fontSize: 10, fontWeight: "700", textTransform: "uppercase" },
  itemName: { color: COLORS.text, fontSize: 11, fontWeight: "600", marginTop: 2 },
  colorDots: { flexDirection: "row", gap: 3, marginTop: 4 },
  colorDot: { width: 8, height: 8, borderRadius: 4, borderWidth: 1, borderColor: COLORS.border },
  fab: {
    position: "absolute",
    bottom: 24,
    right: 20,
    width: 56,
    height: 56,
    borderRadius: 28,
    backgroundColor: COLORS.primary,
    alignItems: "center",
    justifyContent: "center",
    shadowColor: COLORS.primary,
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.4,
    shadowRadius: 8,
    elevation: 8,
  },
});

const m = StyleSheet.create({
  container: { flex: 1, backgroundColor: COLORS.bg },
  header: {
    flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingTop: 16, paddingHorizontal: 20, paddingBottom: 16,
    borderBottomWidth: 1, borderBottomColor: COLORS.border,
  },
  title: { color: COLORS.text, fontWeight: "800", fontSize: 20 },
  imagePicker: { margin: 16, height: 220, borderRadius: 14, overflow: "hidden", backgroundColor: COLORS.surface, borderWidth: 1, borderColor: COLORS.border },
  previewImage: { width: "100%", height: "100%" },
  imagePlaceholder: { flex: 1, alignItems: "center", justifyContent: "center", gap: 8 },
  placeholderText: { color: COLORS.textMuted, fontSize: 14 },
  btnRow: { flexDirection: "row", gap: 12, paddingHorizontal: 16, marginBottom: 8 },
  secondaryBtn: {
    flex: 1, flexDirection: "row", alignItems: "center", justifyContent: "center",
    gap: 6, borderWidth: 1, borderColor: COLORS.primary, borderRadius: 10,
    paddingVertical: 12, backgroundColor: "rgba(168,85,247,0.06)",
  },
  secondaryBtnText: { color: COLORS.primary, fontWeight: "700" },
  sectionLabel: { color: COLORS.text, fontWeight: "700", fontSize: 14, paddingHorizontal: 16, marginTop: 16, marginBottom: 8 },
  chipScroll: { paddingLeft: 16, marginBottom: 8 },
  chip: {
    paddingHorizontal: 14, paddingVertical: 8, borderRadius: 20, marginRight: 8,
    backgroundColor: COLORS.surface, borderWidth: 1, borderColor: COLORS.border,
  },
  chipActive: { backgroundColor: "rgba(168,85,247,0.12)", borderColor: COLORS.primary },
  chipText: { color: COLORS.textMuted, fontWeight: "600" },
  chipTextActive: { color: COLORS.primary },
  input: {
    marginHorizontal: 16, backgroundColor: COLORS.surface, borderRadius: 12, padding: 14,
    color: COLORS.text, borderWidth: 1, borderColor: COLORS.border, fontSize: 15,
  },
  submitBtn: {
    margin: 16, backgroundColor: COLORS.primary, borderRadius: 10, padding: 16, alignItems: "center",
  },
  submitBtnText: { color: "#fff", fontWeight: "700", fontSize: 16 },
});

const o = StyleSheet.create({
  container: { flex: 1, backgroundColor: COLORS.bg },
  header: {
    flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingTop: 16, paddingHorizontal: 20, paddingBottom: 16,
    borderBottomWidth: 1, borderBottomColor: COLORS.border,
  },
  title: { color: COLORS.text, fontWeight: "800", fontSize: 20 },
  notice: {
    margin: 20, backgroundColor: COLORS.surface, borderRadius: 14, padding: 20,
    flexDirection: "row", alignItems: "center", gap: 12,
    borderWidth: 1, borderColor: COLORS.border,
  },
  noticeText: { flex: 1, color: COLORS.textMuted, lineHeight: 20 },
  loadingWrap: { flex: 1, alignItems: "center", justifyContent: "center", gap: 12 },
  loadingText: { color: COLORS.textMuted, fontSize: 16, fontWeight: "600" },
  
  styleRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingHorizontal: 20, marginTop: 20 },
  styleBadge: { flexDirection: "row", alignItems: "center", backgroundColor: COLORS.surface, paddingHorizontal: 12, paddingVertical: 6, borderRadius: 20, borderWidth: 1, borderColor: COLORS.border, gap: 6 },
  styleEmoji: { fontSize: 16 },
  styleText: { color: COLORS.text, fontWeight: "600", fontSize: 14 },
  progress: { color: COLORS.textMuted, fontWeight: "600", fontSize: 14 },
  
  scoreBar: { marginHorizontal: 20, height: 6, backgroundColor: COLORS.surface, borderRadius: 3, overflow: "hidden", marginTop: 16 },
  scoreBarFill: { height: "100%", backgroundColor: COLORS.primary },
  scoreLabel: { marginHorizontal: 20, marginTop: 8, color: COLORS.textMuted, fontSize: 12, textAlign: "center" },

  taxonomyRow: { flexDirection: "row", margin: 20, gap: 16 },
  coreCol: { flex: 2, gap: 12 },
  coreItem: { backgroundColor: COLORS.surface, borderRadius: 12, padding: 8, borderWidth: 1, borderColor: COLORS.border },
  coreThumb: { width: "100%", aspectRatio: 0.9, borderRadius: 8, backgroundColor: COLORS.card, marginBottom: 8 },
  itemLabel: { color: COLORS.primary, fontSize: 11, fontWeight: "800", textTransform: "uppercase" },
  itemName: { color: COLORS.text, fontSize: 12, fontWeight: "600" },
  
  accsCol: { flex: 1, gap: 12 },
  accsItem: { backgroundColor: COLORS.surface, borderRadius: 10, padding: 6, borderWidth: 1, borderColor: COLORS.border, alignItems: "center" },
  accsThumb: { width: "100%", aspectRatio: 1, borderRadius: 6, backgroundColor: COLORS.card, marginBottom: 6 },
  accsLabel: { color: COLORS.textMuted, fontSize: 10, fontWeight: "700", textTransform: "uppercase", textAlign: "center" },
  
  actionRow: { flexDirection: "row", justifyContent: "center", gap: 20, marginTop: 10 },
  actionBtn: { flexDirection: "row", alignItems: "center", justifyContent: "center", paddingVertical: 14, paddingHorizontal: 24, borderRadius: 30, gap: 8, borderWidth: 1 },
  rejectBtn: { borderColor: "#ef444433", backgroundColor: "#ef444411" },
  saveBtn: { borderColor: "rgba(168,85,247,0.3)", backgroundColor: "rgba(168,85,247,0.1)" },
  actionText: { fontWeight: "800", fontSize: 16 },
});
