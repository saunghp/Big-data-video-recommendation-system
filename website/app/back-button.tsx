"use client";

import ArrowBack from "@mui/icons-material/ArrowBack";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import { useRouter } from "next/navigation";

/** Goes to the previous page of this site, where it was scrolled to, or else to the home page. */
export default function BackButton() {
  const router = useRouter();
  function goBack() {
    // Browsers count only pages of this site here. TypeScript doesn't know this one yet.
    const { navigation } = window as Window & { navigation?: { canGoBack: boolean } };
    if (navigation?.canGoBack) router.back();
    else router.replace("/");
  }
  return (
    // Next.js only scrolls a new page to the top if the start of the page is out of view. This box
    // starts far above the button, so that always happens and the header never covers the button.
    <Box sx={{ mt: "-200px", pt: "200px", pointerEvents: "none" }}>
      <Button
        color="inherit"
        startIcon={<ArrowBack />}
        onClick={(e) => {
          if (e.detail > 1) return; // a double click would go back twice
          goBack();
        }}
        sx={{ display: "flex", minHeight: 44, px: 1.5, ml: -1.5, mt: { xs: -1.5, md: -2 }, mb: 1, pointerEvents: "auto" }}
      >
        Back
      </Button>
    </Box>
  );
}
