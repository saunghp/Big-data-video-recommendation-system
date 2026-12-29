"use client";

import Box from "@mui/material/Box";
import ButtonBase from "@mui/material/ButtonBase";
import Link from "next/link";

type Option = { link: string; name: string; detail: string };

/** One link for each dataset, so that every tab can be shared. */
export default function DatasetSwitch({ options, selected }: { options: Option[]; selected: string }) {
  return (
    <Box
      component="nav"
      aria-label="Dataset"
      sx={{ display: "flex", width: "fit-content", maxWidth: "100%", mb: 3, border: 1, borderColor: "divider", borderRadius: 1, overflow: "hidden" }}
    >
      {options.map(({ link, name, detail }) => (
        <ButtonBase
          key={link}
          component={Link}
          href={`/results?data=${link}`}
          // The Back button leaves the page, instead of going through the tabs
          replace
          scroll={false}
          prefetch
          aria-current={link === selected ? "page" : undefined}
          sx={{
            flexDirection: "column", minHeight: 44, px: 2, py: 0.75, borderBottom: "3px solid transparent", fontFamily: "inherit", fontSize: 16, fontWeight: 600,
            color: "text.secondary", "& + &": { borderLeft: 1, borderColor: "divider" },
            "&:hover": { bgcolor: "action.hover" },
            "&[aria-current]": { color: "text.primary", bgcolor: "action.selected", borderBottom: 3, borderBottomColor: "primary.main" },
            "&.Mui-focusVisible": { outline: "3px solid", outlineColor: "primary.main", outlineOffset: -3 },
          }}
        >
          {name}
          <Box component="span" sx={{ fontSize: 13, fontWeight: 400 }}>{detail}</Box>
        </ButtonBase>
      ))}
    </Box>
  );
}
