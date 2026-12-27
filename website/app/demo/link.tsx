"use client";

import MuiLink from "@mui/material/Link";
import Typography from "@mui/material/Typography";
import Link from "next/link";

/** A small way in to the demo profiles. */
export default function DemoLink() {
  return (
    <Typography color="text.secondary" sx={{ mt: 4 }}>
      Just looking?{" "}
      <MuiLink component={Link} href="/demo/family">
        Explore demo profiles
      </MuiLink>
    </Typography>
  );
}
