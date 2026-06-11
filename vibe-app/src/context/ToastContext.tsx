import React, { createContext, useCallback, useContext, useRef, useState } from "react";
import {
  Animated,
  Platform,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { useSettings } from "./SettingsContext";

type ToastVariant = "success" | "error" | "info";

type ToastInput = {
  title?: string;
  message: string;
  variant?: ToastVariant;
  durationMs?: number;
};

type ToastContextType = {
  showToast: (toast: ToastInput) => void;
  hideToast: () => void;
};

type ActiveToast = Required<Pick<ToastInput, "message" | "variant" | "durationMs">> &
  Pick<ToastInput, "title">;

const ToastContext = createContext<ToastContextType | undefined>(undefined);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const { colors } = useSettings();
  const [toast, setToast] = useState<ActiveToast | null>(null);
  const opacity = useRef(new Animated.Value(0)).current;
  const translateY = useRef(new Animated.Value(-10)).current;
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearTimer = useCallback(() => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const hideToast = useCallback(() => {
    clearTimer();
    Animated.parallel([
      Animated.timing(opacity, { toValue: 0, duration: 140, useNativeDriver: true }),
      Animated.timing(translateY, { toValue: -10, duration: 140, useNativeDriver: true }),
    ]).start(({ finished }) => {
      if (finished) setToast(null);
    });
  }, [clearTimer, opacity, translateY]);

  const showToast = useCallback(
    ({ title, message, variant = "info", durationMs = 2600 }: ToastInput) => {
      clearTimer();
      setToast({ title, message, variant, durationMs });
      opacity.setValue(0);
      translateY.setValue(-10);
      Animated.parallel([
        Animated.timing(opacity, { toValue: 1, duration: 180, useNativeDriver: true }),
        Animated.timing(translateY, { toValue: 0, duration: 180, useNativeDriver: true }),
      ]).start();
      timerRef.current = setTimeout(hideToast, durationMs);
    },
    [clearTimer, hideToast, opacity, translateY]
  );

  const accentColor =
    toast?.variant === "success" ? colors.success : toast?.variant === "error" ? colors.danger : colors.primary;
  const iconName =
    toast?.variant === "success" ? "checkmark-circle" : toast?.variant === "error" ? "alert-circle" : "information-circle";

  return (
    <ToastContext.Provider value={{ showToast, hideToast }}>
      {children}
      {toast && (
        <Animated.View
          pointerEvents="box-none"
          style={[
            styles.wrap,
            {
              opacity,
              transform: [{ translateY }],
            },
          ]}
        >
          <TouchableOpacity
            activeOpacity={0.92}
            onPress={hideToast}
            style={[
              styles.toast,
              {
                backgroundColor: colors.surface,
                borderColor: colors.border,
                shadowColor: colors.text,
              },
            ]}
          >
            <View style={[styles.iconWrap, { backgroundColor: `${accentColor}22` }]}>
              <Ionicons name={iconName} size={20} color={accentColor} />
            </View>
            <View style={{ flex: 1 }}>
              {toast.title ? <Text style={[styles.title, { color: colors.text }]}>{toast.title}</Text> : null}
              <Text style={[styles.message, { color: colors.textMuted }]}>{toast.message}</Text>
            </View>
          </TouchableOpacity>
        </Animated.View>
      )}
    </ToastContext.Provider>
  );
}

export function useToast() {
  const context = useContext(ToastContext);
  if (!context) {
    throw new Error("useToast must be used within ToastProvider");
  }
  return context;
}

const styles = StyleSheet.create({
  wrap: {
    position: "absolute",
    top: Platform.select({ ios: 58, android: 42, default: 34 }),
    left: 14,
    right: 14,
    zIndex: 1000,
    elevation: 20,
  },
  toast: {
    minHeight: 58,
    borderRadius: 14,
    borderWidth: 1,
    paddingHorizontal: 12,
    paddingVertical: 10,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    shadowOpacity: 0.16,
    shadowRadius: 14,
    shadowOffset: { width: 0, height: 8 },
  },
  iconWrap: {
    width: 34,
    height: 34,
    borderRadius: 17,
    alignItems: "center",
    justifyContent: "center",
  },
  title: {
    fontSize: 14,
    fontWeight: "800",
    marginBottom: 2,
  },
  message: {
    fontSize: 13,
    lineHeight: 18,
    fontWeight: "600",
  },
});
