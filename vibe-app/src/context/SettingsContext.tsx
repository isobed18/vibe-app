import React, { createContext, useContext, useEffect, useState } from "react";
import * as SecureStore from "expo-secure-store";
import { COLORS } from "../constants/config";

type SettingsContextType = {
  language: "TR" | "EN";
  theme: "dark" | "light";
  isPrivate: boolean;
  notificationsEnabled: boolean;
  allowBattleRequests: "everyone" | "friends" | "none";
  setLanguage: (lang: "TR" | "EN") => Promise<void>;
  setTheme: (theme: "dark" | "light") => Promise<void>;
  setIsPrivate: (val: boolean) => Promise<void>;
  setNotificationsEnabled: (val: boolean) => Promise<void>;
  setAllowBattleRequests: (val: "everyone" | "friends" | "none") => Promise<void>;
  t: (key: string) => string;
  colors: typeof COLORS;
};

const translations: Record<"TR" | "EN", Record<string, string>> = {
  TR: {
    settings: "Ayarlar",
    language: "Dil Seçeneği",
    theme: "Tema",
    theme_dark: "Koyu Tema",
    theme_light: "Açık Tema",
    privacy: "Gizlilik",
    private_account: "Gizli Hesap",
    private_desc: "Profilinizi ve gönderilerinizi sadece takipçileriniz görebilir.",
    notifications: "Bildirimler",
    push_notif: "Anlık Bildirimler",
    push_desc: "Yeni takipçiler, beğeniler ve düellolar hakkında bildirim al.",
    battle_requests: "Düello İstekleri",
    battle_req_desc: "Kimler size düello isteği gönderebilir?",
    everyone: "Herkes",
    friends: "Arkadaşlar",
    none: "Hiç kimse",
    save: "Kaydet",
    back: "Geri",
    followers: "Takipçi",
    following: "Takip",
    custom_battle: "Özel Düello Gönder",
    challenge: "Meydan Oku ⚔️",
    custom_battle_title: "Özel Düello",
    select_vibe: "Vibe Seçin (İsteğe Bağlı)",
    send_request: "İstek Gönder",
    enter_custom_prompt: "Özel Vibe / Stil Girin",
    wardrobe: "Dolap",
    try_on: "Sanal Deneme",
    get_outfit: "Kombin Al",
    items: "Kıyafet",
    all: "Tümü",
    choose_garment: "Kıyafet Seçin",
    choose_person_photo: "Kendi Fotoğrafınızı Yükleyin",
    select_category: "Kategori Seçimi",
    try_on_btn: "Sanal Dene 🪄",
    tries_left_msg: "Bugün için kalan deneme hakkı: ",
    try_on_success: "Sanal Deneme Başarılı!",
  },
  EN: {
    settings: "Settings",
    language: "Language",
    theme: "Theme",
    theme_dark: "Dark Mode",
    theme_light: "Light Mode",
    privacy: "Privacy",
    private_account: "Private Account",
    private_desc: "Only approved followers can see your profile and posts.",
    notifications: "Notifications",
    push_notif: "Push Notifications",
    push_desc: "Get notified of new followers, likes, and battles.",
    battle_requests: "Battle Requests",
    battle_req_desc: "Who can send you battle requests?",
    everyone: "Everyone",
    friends: "Friends",
    none: "None",
    save: "Save",
    back: "Back",
    followers: "Followers",
    following: "Following",
    custom_battle: "Send Custom Battle",
    challenge: "Challenge ⚔️",
    custom_battle_title: "Custom Battle",
    select_vibe: "Select Vibe (Optional)",
    send_request: "Send Request",
    enter_custom_prompt: "Enter Custom Vibe / Style",
    wardrobe: "Wardrobe",
    try_on: "Virtual Try-On",
    get_outfit: "Get Outfit",
    items: "Items",
    all: "All",
    choose_garment: "Select Garment",
    choose_person_photo: "Upload Your Photo",
    select_category: "Select Category",
    try_on_btn: "Try On 🪄",
    tries_left_msg: "Tries left today: ",
    try_on_success: "Try-On Successful!",
  },
};

const SettingsContext = createContext<SettingsContextType | undefined>(undefined);

export function SettingsProvider({ children }: { children: React.ReactNode }) {
  const [language, setLangState] = useState<"TR" | "EN">("TR");
  const [theme, setThemeState] = useState<"dark" | "light">("dark");
  const [isPrivate, setIsPrivateState] = useState(false);
  const [notificationsEnabled, setNotificationsState] = useState(true);
  const [allowBattleRequests, setAllowBattleRequestsState] = useState<"everyone" | "friends" | "none">("everyone");

  useEffect(() => {
    // Load saved settings
    const loadSettings = async () => {
      try {
        const lang = await SecureStore.getItemAsync("settings_language");
        if (lang === "TR" || lang === "EN") setLangState(lang);

        const thm = await SecureStore.getItemAsync("settings_theme");
        if (thm === "dark" || thm === "light") setThemeState(thm);

        const priv = await SecureStore.getItemAsync("settings_private");
        if (priv) setIsPrivateState(priv === "true");

        const notif = await SecureStore.getItemAsync("settings_notifications");
        if (notif) setNotificationsState(notif === "true");

        const reqs = await SecureStore.getItemAsync("settings_battle_requests");
        if (reqs === "everyone" || reqs === "friends" || reqs === "none") {
          setAllowBattleRequestsState(reqs);
        }
      } catch {}
    };
    loadSettings();
  }, []);

  const setLanguage = async (val: "TR" | "EN") => {
    setLangState(val);
    await SecureStore.setItemAsync("settings_language", val);
  };

  const setTheme = async (val: "dark" | "light") => {
    setThemeState(val);
    await SecureStore.setItemAsync("settings_theme", val);
  };

  const setIsPrivate = async (val: boolean) => {
    setIsPrivateState(val);
    await SecureStore.setItemAsync("settings_private", val ? "true" : "false");
  };

  const setNotificationsEnabled = async (val: boolean) => {
    setNotificationsState(val);
    await SecureStore.setItemAsync("settings_notifications", val ? "true" : "false");
  };

  const setAllowBattleRequests = async (val: "everyone" | "friends" | "none") => {
    setAllowBattleRequestsState(val);
    await SecureStore.setItemAsync("settings_battle_requests", val);
  };

  const t = (key: string): string => {
    return translations[language][key] || key;
  };

  const colors = theme === "dark" ? COLORS : {
    ...COLORS,
    bg: "#f3f4f6",
    surface: "#ffffff",
    card: "#f9fafb",
    border: "#e5e7eb",
    text: "#111827",
    textMuted: "#6b7280",
  };

  return (
    <SettingsContext.Provider
      value={{
        language,
        theme,
        isPrivate,
        notificationsEnabled,
        allowBattleRequests,
        setLanguage,
        setTheme,
        setIsPrivate,
        setNotificationsEnabled,
        setAllowBattleRequests,
        t,
        colors,
      }}
    >
      {children}
    </SettingsContext.Provider>
  );
}

export function useSettings() {
  const context = useContext(SettingsContext);
  if (!context) {
    throw new Error("useSettings must be used within SettingsProvider");
  }
  return context;
}
