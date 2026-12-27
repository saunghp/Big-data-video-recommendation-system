"use client";

import Button from "@mui/material/Button";
import BackButton from "../../back-button";
import { ApiDown } from "../../shell";

export default function MovieError({ retry }: { error: unknown; retry: () => void }) {
  return (
    <>
      <BackButton />
      <ApiDown />
      <Button onClick={retry} sx={{ mt: 2 }}>
        Try again
      </Button>
    </>
  );
}
