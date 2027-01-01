import Box from "@mui/material/Box";
import Container from "@mui/material/Container";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import Image from "next/image";
import Link from "next/link";
import { connection } from "next/server";
import { Suspense } from "react";
import { hasKey } from "./tmdb";

/** TMDB asks for its logo and this exact sentence. Without a key, the website uses nothing from TMDB. */
async function Credit() {
  await connection(); // the key is set when the server starts, not when the website is built
  if (!hasKey()) return null;
  return (
    <Stack direction="row" sx={{ mt: 2, gap: 2, alignItems: "center" }}>
      <Image src="/tmdb.svg" alt="TMDB" width={123} height={16} style={{ flexShrink: 0 }} />
      <Typography variant="body2" color="text.secondary">
        This product uses the TMDB API but is not endorsed or certified by TMDB.
      </Typography>
    </Stack>
  );
}

export default function Footer() {
  return (
    <Container component="footer" maxWidth="lg" sx={{ pb: 5 }}>
      <Box sx={{ pt: 1.5, borderTop: 1, borderColor: "divider" }}>
        <Box
          sx={{
            mb: 0.5,
            "& a": {
              display: "inline-flex", alignItems: "center", minHeight: 44, color: "text.primary",
              textDecoration: "underline", textUnderlineOffset: "3px", textDecorationColor: "rgba(251, 238, 233, 0.4)",
            },
            "& a:hover": { textDecorationColor: "currentcolor" },
          }}
        >
          <Link href="/results">How well does it work?</Link>
        </Box>
        <Typography variant="body2" color="text.secondary">
          We save your likes and hidden movies under a random cookie, and delete them after 90 days without a visit
          (backups: up to 7 days later). To prevent abuse, your IP address stays in memory for up to an hour.
        </Typography>
        <Suspense fallback={null}>
          <Credit />
        </Suspense>
      </Box>
    </Container>
  );
}
