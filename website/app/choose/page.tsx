import type { Metadata } from "next";
import BackButton from "../back-button";
import ChooseAgain from "./again";

export const metadata: Metadata = {
  title: "Choose movies",
  description: "Pick movies you like to get recommendations",
};

export default function ChoosePage() {
  return (
    <>
      <BackButton />
      <ChooseAgain />
    </>
  );
}
