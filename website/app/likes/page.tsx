import type { Metadata } from "next";
import LikesView from "./view";

export const metadata: Metadata = {
  title: "My likes",
  description: "The movies you like",
};

export default function LikesPage() {
  return <LikesView />;
}
