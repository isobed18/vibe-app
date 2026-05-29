/**
 * Push Notification registration hook.
 *
 * On mount:
 *  1. Request permission (shows system dialog on first run)
 *  2. Get Expo push token
 *  3. POST the token to user-service via /auth/push-token
 *  4. Set up a foreground notification listener that shows an in-app alert
 *
 * Usage: call once from the root layout after the user is authenticated.
 */
import { useEffect, useRef } from "react";
import * as Notifications from "expo-notifications";
import { Platform, Alert } from "react-native";
import { authApi } from "../services/api";

// Configure how notifications are displayed when the app is in foreground
Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowAlert: true,
    shouldPlaySound: true,
    shouldSetBadge: true,
    shouldShowBanner: true,
    shouldShowList: true,
  }),
});

export function usePushNotifications(isAuthenticated: boolean) {
  const notificationListener = useRef<Notifications.EventSubscription | undefined>(undefined);
  const responseListener = useRef<Notifications.EventSubscription | undefined>(undefined);

  useEffect(() => {
    if (!isAuthenticated) return;

    registerForPushNotificationsAsync().then((token) => {
      if (token) {
        authApi.registerPushToken(token).catch(() => {
          // Silently fail — push is non-critical
        });
      }
    });

    // Listen to foreground notifications
    notificationListener.current = Notifications.addNotificationReceivedListener(
      (notification) => {
        const { title, body } = notification.request.content;
        // Show a native alert for foreground notifications
        if (title) {
          Alert.alert(title, body ?? undefined);
        }
      }
    );

    // Listen to notification taps (background / killed app)
    responseListener.current = Notifications.addNotificationResponseReceivedListener(
      (_response) => {
        // Could navigate to the relevant screen based on data.type
        // For now, just let Expo Router handle it via lastNotificationResponse
      }
    );

    return () => {
      notificationListener.current?.remove();
      responseListener.current?.remove();
    };
  }, [isAuthenticated]);
}

async function registerForPushNotificationsAsync(): Promise<string | null> {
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
