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
import { useSettings } from "../../src/context/SettingsContext";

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
  const m = getStylesM(colors);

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
            placeholderTextColor={colors.textMuted}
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

// ── Outfit Recommendation Modal (Outfit Transformer — 3 modes) ────────────────
// Mode 1: outfits  → best full outfits assembled from your own wardrobe (CP)
// Mode 2: complete → items from your wardrobe that complete a seed item (CIR)
// Mode 3: polyvore → items from the full Polyvore catalog that complete it (CIR/KNN)
const LOADING_MSGS = [
  "En uyumlu parçaları seçiyoruz…",
  "Stil uyumu hesaplanıyor…",
  "Binlerce kombin taranıyor…",
  "Neredeyse hazır…",
];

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
  const { colors } = useSettings();
  const m = getRecStyles(colors);

  type Mode = "outfits" | "withItem" | "complete" | "polyvore";
  const [mode, setMode] = useState<Mode>("outfits");
  const [outfits, setOutfits] = useState<any[]>([]);
  const [itemsOut, setItemsOut] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [msgIdx, setMsgIdx] = useState(0);

  const thumb = (url?: string | null) => (url ? normalizeMediaUrl(url) ?? url : undefined);
  const byId = (id: string) => items.find((i) => i.id === id);
  const isOutfitView = mode === "outfits" || mode === "withItem";

  useEffect(() => {
    if (!loading) return;
    const t = setInterval(() => setMsgIdx((i) => (i + 1) % LOADING_MSGS.length), 1100);
    return () => clearInterval(t);
  }, [loading]);

  const run = useCallback(async (which: Mode) => {
    setLoading(true);
    setOutfits([]);
    setItemsOut([]);
    setMsgIdx(0);
    try {
      if (which === "outfits") {
        const { data } = await wardrobeApi.recommendOutfits(8);
        setOutfits(data.recommendations ?? []);
      } else if (which === "withItem" && completeItemId) {
        // Best outfits from your wardrobe that INCLUDE the tapped item.
        const { data } = await wardrobeApi.recommendOutfits(8, completeItemId);
        setOutfits(data.recommendations ?? []);
      } else if (which === "complete" && completeItemId) {
        const { data } = await wardrobeApi.completeLook(completeItemId, 8);
        setItemsOut((data.complements ?? []).map((c: any) => ({
          score: c.score, image_url: c.item?.image_url, label: c.item?.label, name: c.item?.name,
        })));
      } else if (which === "polyvore" && completeItemId) {
        const { data } = await wardrobeApi.recommendFromPolyvore([completeItemId], "", 12);
        setItemsOut((data.suggestions ?? []).map((sgg: any) => ({
          score: sgg.score, image_url: sgg.image_url, label: sgg.category, name: "",
        })));
      }
    } catch {
      Alert.alert("Hata", "Öneri alınamadı (model çalışıyor mu?)");
    } finally {
      setLoading(false);
    }
  }, [completeItemId]);

  useEffect(() => {
    if (!visible) return;
    const initial: Mode = completeItemId ? "withItem" : "outfits";
    setMode(initial);
    run(initial);
  }, [visible, completeItemId, run]);

  const switchMode = (next: Mode) => {
    setMode(next);
    run(next);
  };

  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet">
      <View style={m.container}>
        <View style={m.header}>
          <Text style={m.title}>✨ Kombin Önerisi</Text>
          <TouchableOpacity onPress={onClose}><Ionicons name="close" size={26} color={colors.text} /></TouchableOpacity>
        </View>

        <View style={m.tabs}>
          {completeItemId ? (
            <>
              <ModeTab label="Bu Parçayla Kombinler" active={mode === "withItem"} onPress={() => switchMode("withItem")} c={colors} />
              <ModeTab label="Parça Öner" active={mode === "complete"} onPress={() => switchMode("complete")} c={colors} />
              <ModeTab label="Polyvore" active={mode === "polyvore"} onPress={() => switchMode("polyvore")} c={colors} />
            </>
          ) : (
            <ModeTab label="Dolabımdan Kombin" active onPress={() => {}} c={colors} />
          )}
        </View>

        {loading ? (
          <View style={m.loadingWrap}>
            <ActivityIndicator color={colors.primary} size="large" />
            <Text style={m.loadingText}>{LOADING_MSGS[msgIdx]}</Text>
          </View>
        ) : (
          <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 40 }}>
            {isOutfitView && completeItemId && byId(completeItemId) && (
              <View style={m.seedRow}>
                <Image source={{ uri: thumb(byId(completeItemId)!.image_url) }} style={m.seedThumb} />
                <Text style={m.seedText}>Bu parçanın olduğu en iyi kombinler</Text>
              </View>
            )}
            {isOutfitView && outfits.map((o, i) => (
              <View key={i} style={m.outfitCard}>
                <View style={m.scoreChip}><Text style={m.scoreChipText}>Uyum {Math.round((o.score ?? 0) * 100)}%</Text></View>
                <View style={m.outfitRow}>
                  {(o.items ?? []).map((it: any) => (
                    <View key={it.id} style={[m.outfitItem, completeItemId === it.id && m.outfitItemPinned]}>
                      <Image source={{ uri: thumb(it.image_url) }} style={m.outfitThumb} />
                      <Text style={m.itemLabel} numberOfLines={1}>{it.label}</Text>
                    </View>
                  ))}
                </View>
              </View>
            ))}
            {isOutfitView && !outfits.length && <Text style={m.empty}>Kombin önerisi için en az bir üst ve alt gerekli.</Text>}

            {!isOutfitView && (
              <>
                {completeItemId && byId(completeItemId) && (
                  <View style={m.seedRow}>
                    <Image source={{ uri: thumb(byId(completeItemId)!.image_url) }} style={m.seedThumb} />
                    <Text style={m.seedText}>
                      {mode === "polyvore" ? "Bunu Polyvore katalogundan tamamlıyoruz" : "Bunu dolabından tamamlıyoruz"}
                    </Text>
                  </View>
                )}
                <View style={m.grid}>
                  {itemsOut.map((it, i) => (
                    <View key={i} style={m.gridCard}>
                      <Image source={{ uri: thumb(it.image_url) }} style={m.gridThumb} />
                      <View style={m.gridScore}><Text style={m.gridScoreText}>{(it.score ?? 0).toFixed(1)}</Text></View>
                      {it.label ? <Text style={m.itemLabel} numberOfLines={1}>{it.label}</Text> : null}
                    </View>
                  ))}
                </View>
                {!itemsOut.length && <Text style={m.empty}>Öneri bulunamadı.</Text>}
              </>
            )}
          </ScrollView>
        )}
      </View>
    </Modal>
  );
}

function ModeTab({ label, active, onPress, c }: { label: string; active: boolean; onPress: () => void; c: any }) {
  return (
    <TouchableOpacity
      style={[{ flex: 1, paddingVertical: 10, borderRadius: 10, alignItems: "center", borderWidth: 1, borderColor: c.border },
        active && { backgroundColor: "rgba(168,85,247,0.12)", borderColor: c.primary }]}
      onPress={onPress}
    >
      <Text style={{ color: active ? c.primary : c.textMuted, fontWeight: "700", fontSize: 13 }}>{label}</Text>
    </TouchableOpacity>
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
    scoreChip: { alignSelf: "flex-start", backgroundColor: "rgba(168,85,247,0.15)", borderRadius: 999, paddingHorizontal: 10, paddingVertical: 3, marginBottom: 10 },
    scoreChipText: { color: colors.primary, fontWeight: "800", fontSize: 12 },
    outfitRow: { flexDirection: "row", flexWrap: "wrap", gap: 10 },
    outfitItem: { alignItems: "center", width: 70 },
    outfitItemPinned: { borderWidth: 2, borderColor: colors.primary, borderRadius: 12, padding: 2 },
    outfitThumb: { width: 64, height: 64, borderRadius: 10, backgroundColor: colors.surface },
    itemLabel: { color: colors.textMuted, fontSize: 10, marginTop: 4 },
    seedRow: { flexDirection: "row", alignItems: "center", gap: 12, marginBottom: 14 },
    seedThumb: { width: 56, height: 56, borderRadius: 10, backgroundColor: colors.surface },
    seedText: { color: colors.text, fontSize: 14, fontWeight: "600", flex: 1 },
    grid: { flexDirection: "row", flexWrap: "wrap", gap: 10 },
    gridCard: { width: "30%", aspectRatio: 0.8, backgroundColor: colors.card, borderRadius: 12, overflow: "hidden", borderWidth: 1, borderColor: colors.border },
    gridThumb: { width: "100%", height: "78%", backgroundColor: colors.surface },
    gridScore: { position: "absolute", top: 6, right: 6, backgroundColor: "rgba(0,0,0,0.6)", borderRadius: 8, paddingHorizontal: 6, paddingVertical: 2 },
    gridScoreText: { color: "#fff", fontSize: 11, fontWeight: "700" },
    empty: { color: colors.textMuted, textAlign: "center", marginTop: 40, fontSize: 14 },
  });
}


// ── Virtual Try-On Section ──────────────────────────────────────────────────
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

  const [activeTab, setActiveTab] = useState<"closet" | "tryon">("closet");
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
          <Text style={s.title}>{t("wardrobe")}</Text>
          <Text style={s.subtitle}>{items.length} {t("items")}</Text>
        </View>
        <TouchableOpacity style={s.outfitBtn} onPress={() => { setCompleteItemId(undefined); setOutfitVisible(true); }}>
          <Ionicons name="sparkles" size={16} color={colors.primary} />
          <Text style={s.outfitBtnText}>{t("get_outfit")}</Text>
        </TouchableOpacity>
      </View>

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
        </>
      )}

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
      backgroundColor: "rgba(168,85,247,0.08)",
    },
    outfitBtnText: { color: colors.primary, fontWeight: "700", fontSize: 14 },
    filterScroll: { maxHeight: 52, backgroundColor: colors.surface, borderBottomWidth: 1, borderBottomColor: colors.border },
    filterChip: {
      paddingHorizontal: 12,
      paddingVertical: 6,
      borderRadius: 16,
      backgroundColor: colors.card,
      borderWidth: 1,
      borderColor: colors.border,
    },
    filterChipActive: { backgroundColor: "rgba(168,85,247,0.12)", borderColor: colors.primary },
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
      borderRadius: 12,
      overflow: "hidden",
      borderWidth: 1,
      borderColor: colors.border,
    },
    itemImage: {
      width: ITEM_SIZE,
      height: ITEM_SIZE * 1.1,
      backgroundColor: colors.card,
    },
    itemInfo: { padding: 6 },
    itemLabel: { color: colors.primary, fontSize: 10, fontWeight: "700", textTransform: "uppercase" },
    itemName: { color: colors.text, fontSize: 11, fontWeight: "600", marginTop: 2 },
    colorDots: { flexDirection: "row", gap: 3, marginTop: 4 },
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
      backgroundColor: "rgba(168,85,247,0.08)",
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
      backgroundColor: "rgba(168,85,247,0.08)",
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
      paddingVertical: 12, backgroundColor: "rgba(168,85,247,0.06)",
    },
    secondaryBtnText: { color: colors.primary, fontWeight: "700" },
    sectionLabel: { color: colors.text, fontWeight: "700", fontSize: 14, paddingHorizontal: 16, marginTop: 16, marginBottom: 8 },
    chipScroll: { paddingLeft: 16, marginBottom: 8 },
    chip: {
      paddingHorizontal: 14, paddingVertical: 8, borderRadius: 20, marginRight: 8,
      backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border,
    },
    chipActive: { backgroundColor: "rgba(168,85,247,0.12)", borderColor: colors.primary },
    chipText: { color: colors.textMuted, fontWeight: "600" },
    chipTextActive: { color: colors.primary },
    input: {
      marginHorizontal: 16, backgroundColor: colors.surface, borderRadius: 12, padding: 14,
      color: colors.text, borderWidth: 1, borderColor: colors.border, fontSize: 15,
    },
    submitBtn: {
      margin: 16, backgroundColor: colors.primary, borderRadius: 10, padding: 16, alignItems: "center",
    },
    submitBtnText: { color: "#fff", fontWeight: "700", fontSize: 16 },
  });
