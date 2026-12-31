import { AppRouterCacheProvider } from "@mui/material-nextjs/v16-appRouter";
import type { Metadata } from "next";
import { Geist } from "next/font/google";
import Footer from "./footer";
import Providers from "./providers";
import Shell from "./shell";

const geist = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Video recommender",
  description: "Movie recommendations with Spark, Kafka and Redis",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={geist.variable} suppressHydrationWarning>
      <body>
        <AppRouterCacheProvider>
          <Providers>
            <Shell footer={<Footer />}>{children}</Shell>
          </Providers>
        </AppRouterCacheProvider>
      </body>
    </html>
  );
}
