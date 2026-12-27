"use client";

import ToggleButton from "@mui/material/ToggleButton";
import ToggleButtonGroup from "@mui/material/ToggleButtonGroup";
import { useState, type ReactNode } from "react";

/** Shows one dataset's results at a time. */
export default function DatasetSwitch({ options }: { options: { name: string; content: ReactNode }[] }) {
  const [selected, setSelected] = useState(options[0].name);
  return (
    <>
      <ToggleButtonGroup
        exclusive
        size="small"
        value={selected}
        onChange={(_, name: string | null) => name && setSelected(name)}
        aria-label="Dataset"
        sx={{ mb: 3, flexWrap: "wrap" }}
      >
        {options.map(({ name }) => (
          <ToggleButton key={name} value={name} sx={{ px: 2, textTransform: "none" }}>
            {name}
          </ToggleButton>
        ))}
      </ToggleButtonGroup>
      {options.find(({ name }) => name === selected)?.content}
    </>
  );
}
