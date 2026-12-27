"use client";

import Button from "@mui/material/Button";
import { ApiDown } from "../../shell";

export default function MovieError({ retry }: { error: unknown; retry: () => void }) {
  return (
    <>
      <ApiDown />
      <Button onClick={retry} sx={{ mt: 2 }}>
        Try again
      </Button>
    </>
  );
}
