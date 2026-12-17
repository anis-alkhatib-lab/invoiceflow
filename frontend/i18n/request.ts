import { getRequestConfig } from "next-intl/server";
import en from "@/messages/en.json";
import ar from "@/messages/ar.json";

export default getRequestConfig(async ({ requestLocale }) => {
  const locale = await requestLocale === "ar" ? "ar" : "en";
  return { locale, messages: locale === "ar" ? ar : en, timeZone: "UTC" };
});
