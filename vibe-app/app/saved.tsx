/**
 * Saved screen — everything the user bookmarked, in one place:
 *   Ürünler   → swipe items saved with swipe-down / the save button
 *   Kombinler → user-composed outfits (wardrobe + catalog pieces) and
 *               AI suggestions saved from the recommendation feed
 */
import React, { useCallback, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  Image,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect, useRouter } from "expo-router";
import { colorWithAlpha, normalizeMediaUrl } from "../src/constants/config";
import { swipeApi, wardrobeApi } from "../src/services/api";
import { useSettings } from "../src/context/SettingsContext";

type Tab = "items" | "outfits";

export default function SavedScreen() {
  const { colors } = useSettings();
  const s = getStyles(colors);
  const router = useRouter();

  const [tab, setTab] = useState<Tab>("items");
  const [items, setItems] = useState<any[]>([]);
  const [outfits, setOutfits] = useState<any[]>([]);
  const [aiOutfits, setAiOutfits] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const thumb = (url?: string | null) => (url ? normalizeMediaUrl(url) ?? url : undefined);

  const load = useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true);
    try {
      const [savedItems, savedOutfits, aiSaved] = await Promise.allSettled([
        swipeApi.saved(),
        wardrobeApi.listOutfits(),
        wardrobeApi.saved(),
      ]);
      if (savedItems.status === "fulfilled") setItems(savedItems.value.data.items ?? []);
      if (savedOutfits.status === "fulfilled") setOutfits(savedOutfits.value.data.outfits ?? []);
      if (aiSaved.status === "fulfilled") setAiOutfits(aiSaved.value.data.saved ?? []);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useFocusEffect(useCallback(() => { load(); }, [load]));

  const unsaveItem = (item: any) => {
    Alert.alert("Kaydı kaldır", `"${item.name}" kaydedilenlerden çıkarılsın mı?`, [
      { text: "Vazgeç", style: "cancel" },
      {
        text: "Kaldır", style: "destructive",
        onPress: async () => {
          try { await swipeApi.unsave(item.id); load(); } catch {}
        },
      },
    ]);
  };

  const deleteOutfit = (outfit: any) => {
    Alert.alert("Kombini sil", `"${outfit.name || "Kombin"}" silinsin mi?`, [
      { text: "Vazgeç", style: "cancel" },
      {
        text: "Sil", style: "destructive",
        onPress: async () => {
          try { await wardrobeApi.deleteOutfit(outfit.id); load(); } catch {}
        },
      },
    ]);
  };

  const renderOutfitCard = (o: any, kind: "composed" | "ai") => (
    <View key={`${kind}-${o.id ?? o.outfit_hash}`} style={s.outfitCard}>
      <View style={s.outfitHeader}>
        <View style={{ flex: 1 }}>
          <Text style={s.outfitName} numberOfLines={1}>
            {o.name || (kind === "ai" ? "AI önerisi" : "Kombin")}
          </Text>
          <Text style={s.outfitMeta}>
            {kind === "ai" ? `✨ AI · ${o.style ?? ""}` : "🧵 Kendi kombinin"}
            {typeof (o.score ?? o.combined_score) === "number"
              ? ` · Uyum ${Math.round((o.score ?? o.combined_score) * 100)}%`
              : ""}
          </Text>
        </View>
        {kind === "composed" && (
          <TouchableOpacity onPress={() => deleteOutfit(o)} hitSlop={8}>
            <Ionicons name="trash-outline" size={18} color={colors.textMuted} />
          </TouchableOpacity>
        )}
      </View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
        {(o.items ?? []).map((it: any, idx: number) => (
          <View key={it.id ?? idx} style={s.outfitItem}>
            <Image
              source={{ uri: thumb(it.display_image_url || it.image_url) }}
              style={s.outfitThumb}
            />
            <Text style={s.outfitItemLabel} numberOfLines={1}>
              {it.source === "catalog" ? `🛍 ${it.label}` : it.label}
            </Text>
          </View>
        ))}
      </ScrollView>
    </View>
  );

  return (
    <View style={s.container}>
      <View style={s.header}>
        <TouchableOpacity onPress={() => router.back()} hitSlop={8}>
          <Ionicons name="chevron-back" size={26} color={colors.text} />
        </TouchableOpacity>
        <Text style={s.title}>Kaydedilenler</Text>
        <View style={{ width: 26 }} />
      </View>

      <View style={s.segmentBar}>
        {([
          { key: "items", label: `Ürünler (${items.length})` },
          { key: "outfits", label: `Kombinler (${outfits.length + aiOutfits.length})` },
        ] as const).map((t) => (
          <TouchableOpacity
            key={t.key}
            style={[s.segmentBtn, tab === t.key && s.segmentBtnActive]}
            onPress={() => setTab(t.key)}
          >
            <Text style={[s.segmentText, tab === t.key && s.segmentTextActive]}>{t.label}</Text>
          </TouchableOpacity>
        ))}
      </View>

      {loading ? (
        <View style={s.center}><ActivityIndicator size="large" color={colors.primary} /></View>
      ) : tab === "items" ? (
        items.length === 0 ? (
          <View style={s.center}>
            <Ionicons name="bookmark-outline" size={64} color={colors.border} />
            <Text style={s.emptyTitle}>Henüz kaydedilen ürün yok</Text>
            <Text style={s.emptySub}>Swipe ekranında beğendiğin parçayı aşağı kaydırarak kaydet.</Text>
          </View>
        ) : (
          <FlatList
            data={items}
            keyExtractor={(i) => i.id}
            numColumns={2}
            contentContainerStyle={{ padding: 16, gap: 12 }}
            columnWrapperStyle={{ gap: 12 }}
            refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => load(true)} tintColor={colors.primary} />}
            renderItem={({ item }) => (
              <TouchableOpacity style={s.itemCard} onLongPress={() => unsaveItem(item)} activeOpacity={0.85}>
                <Image source={{ uri: thumb(item.image_url) }} style={s.itemImage} />
                <View style={s.itemInfo}>
                  <Text style={s.itemName} numberOfLines={1}>{item.name}</Text>
                  <Text style={s.itemMeta} numberOfLines={1}>{item.category ?? "katalog"}</Text>
                </View>
                <TouchableOpacity style={s.unsaveBtn} onPress={() => unsaveItem(item)} hitSlop={6}>
                  <Ionicons name="bookmark" size={16} color={colors.primary} />
                </TouchableOpacity>
              </TouchableOpacity>
            )}
          />
        )
      ) : outfits.length + aiOutfits.length === 0 ? (
        <View style={s.center}>
          <Ionicons name="shirt-outline" size={64} color={colors.border} />
          <Text style={s.emptyTitle}>Henüz kaydedilen kombin yok</Text>
          <Text style={s.emptySub}>Oluştur ekranından kombin kur ve kaydet — katalog parçaları da olur.</Text>
        </View>
      ) : (
        <ScrollView
          contentContainerStyle={{ padding: 16, paddingBottom: 40, gap: 12 }}
          refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => load(true)} tintColor={colors.primary} />}
        >
          {outfits.map((o) => renderOutfitCard(o, "composed"))}
          {aiOutfits.map((o) => renderOutfitCard(o, "ai"))}
        </ScrollView>
      )}
    </View>
  );
}

const getStyles = (colors: any) => StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  header: {
    flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingTop: 56, paddingHorizontal: 16, paddingBottom: 12,
  },
  title: { color: colors.text, fontWeight: "800", fontSize: 20 },
  segmentBar: {
    flexDirection: "row", marginHorizontal: 16, marginBottom: 8,
    backgroundColor: colors.surface, borderRadius: 12, borderWidth: 1,
    borderColor: colors.border, overflow: "hidden",
  },
  segmentBtn: { flex: 1, paddingVertical: 11, alignItems: "center" },
  segmentBtnActive: { backgroundColor: colors.primary },
  segmentText: { color: colors.textMuted, fontWeight: "700", fontSize: 13 },
  segmentTextActive: { color: "#fff" },
  center: { flex: 1, alignItems: "center", justifyContent: "center", padding: 32 },
  emptyTitle: { color: colors.text, fontSize: 17, fontWeight: "800", marginTop: 16 },
  emptySub: { color: colors.textMuted, fontSize: 13, textAlign: "center", marginTop: 6 },
  itemCard: {
    flex: 1, backgroundColor: colors.surface, borderRadius: 12, overflow: "hidden",
    borderWidth: 1, borderColor: colors.border,
  },
  itemImage: { width: "100%", aspectRatio: 0.8, backgroundColor: colors.card },
  itemInfo: { padding: 10 },
  itemName: { color: colors.text, fontSize: 13, fontWeight: "700" },
  itemMeta: { color: colors.textMuted, fontSize: 11, marginTop: 2 },
  unsaveBtn: {
    position: "absolute", top: 8, right: 8, width: 28, height: 28, borderRadius: 14,
    backgroundColor: colorWithAlpha(colors.surface, 0.92), alignItems: "center", justifyContent: "center",
    borderWidth: 1, borderColor: colors.border,
  },
  outfitCard: {
    backgroundColor: colors.surface, borderRadius: 14, padding: 12,
    borderWidth: 1, borderColor: colors.border,
  },
  outfitHeader: { flexDirection: "row", alignItems: "center", marginBottom: 10, gap: 8 },
  outfitName: { color: colors.text, fontWeight: "800", fontSize: 15 },
  outfitMeta: { color: colors.textMuted, fontSize: 12, marginTop: 2, fontWeight: "600" },
  outfitItem: { alignItems: "center", width: 72 },
  outfitThumb: { width: 68, height: 76, borderRadius: 10, backgroundColor: colors.card },
  outfitItemLabel: { color: colors.textMuted, fontSize: 10, marginTop: 4 },
});
