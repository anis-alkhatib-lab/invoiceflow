import type { Metadata } from "next";
import { NextIntlClientProvider } from "next-intl";
import { setRequestLocale } from "next-intl/server";
import { notFound } from "next/navigation";
import "@fontsource-variable/dm-sans";
import "@fontsource-variable/noto-sans-arabic";
import "../globals.css";

import en from "@/messages/en.json";
import ar from "@/messages/ar.json";

export const metadata: Metadata = {
  title: "InvoiceFlow",
  description: "Local invoice review in English and Arabic",
};

export function generateStaticParams() {
  return [{ locale: "en" }, { locale: "ar" }];
}

export default async function Layout({ children, params }: LayoutProps<"/[locale]">) {
  const { locale } = await params;
  if (locale !== "en" && locale !== "ar") notFound();
  setRequestLocale(locale);
  return (
    <html lang={locale} dir={locale === "ar" ? "rtl" : "ltr"}>
      <body>
        <NextIntlClientProvider locale={locale} messages={locale === "ar" ? ar : en} timeZone="UTC">
          {children}
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
