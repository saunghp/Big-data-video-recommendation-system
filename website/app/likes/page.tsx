import type { Metadata } from "next";
import BackButton from "../back-button";
import LikesView from "./view";

export const metadata: Metadata = {
  title: "My likes",
  description: "The movies you like",
};

export default function LikesPage() {
  return (
    <>
      <BackButton />
      <LikesView />
    </>
  );
}
