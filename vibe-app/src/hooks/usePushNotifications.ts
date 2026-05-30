/**
 * Push Notification registration hook.
 *
 * Expo Go cannot use remote push notifications with expo-notifications on SDK
 * 53+. Keep the module out of the Expo Go runtime and no-op there so local
 * testing can continue. Development/standalone builds still register normally.
 */
import { useEffect } from "react";
import Constants from "expo-constants";
import { Platform, Alert } from "react-native";
import { authApi } from "../services/api";

type NotificationsModule = typeof import("expo-notifications");

let notificationsModule: NotificationsModule | null | undefined;

async function loadNotifications(): Promise<NotificationsModule | null> {
  if (Constants.appOwnership === "expo") {
    return null;
  }
  if (notificationsModule !== undefined) {
    return notificationsModule;
  }

  try {
    const module = await import("expo-notifications");
    module.setNotificationHandler({
      handleNotification: async () => ({
        shouldShowAlert: true,
        shouldPlaySound: true,
        shouldSetBadge: true,
        shouldShowBanner: true,
        shouldShowList: true,
      }),
    });
    notificationsModule = module;
    return module;
  } catch {
    notificationsModule = null;
    return null;
  }
}

export function usePushNotifications(isAuthenticated: boolean) {
  useEffect(() => {
    if (!isAuthenticated) return;

    let mounted = true;
    let notificationListener: { remove: () => void } | undefined;
    let responseListener: { remove: () => void } | undefined;

    (async () => {
      const Notifications = await loadNotifications();
      if (!mounted || !Notifications) return;

      const token = await registerForPushNotificationsAsync(Notifications);
      if (token) {
        authApi.registerPushToken(token).catch(() => {
          // Push is non-critical; keep the app usable if registration fails.
        });
      }

      notificationListener = Notifications.addNotificationReceivedListener(
        (notification) => {
          const { title, body } = notification.request.content;
          if (title) {
            Alert.alert(title, body ?? undefined);
          }
        }
      );

      responseListener = Notifications.addNotificationResponseReceivedListener(
        () => {
          // Future navigation hook: route by notification data when needed.
        }
      );
    })();

    return () => {
      mounted = false;
      notificationListener?.remove();
      responseListener?.remove();
    };
  }, [isAuthenticated]);
}

async function registerForPushNotificationsAsync(
  Notifications: NotificationsModule
): Promise<string | null> {
  if (Platform.OS === "android") {
    await Notifications.setNotificationChannelAsync("default", {
      name: "default",
      importance: Notifications.AndroidImportance.MAX,
      vibrationPattern: [0, 250, 250, 250],
      lightColor: "#FF6B35",
    });
  }

  const { status: existingStatus } = await Notifications.getPermissionsAsync();
  let finalStatus = existingStatus;

  if (existingStatus !== "granted") {
    const { status } = await Notifications.requestPermissionsAsync();
    finalStatus = status;
  }

  if (finalStatus !== "granted") {
    return null;
  }

  try {
    const tokenData = await Notifications.getExpoPushTokenAsync();
    return tokenData.data;
  } catch {
    return null;
  }
}
