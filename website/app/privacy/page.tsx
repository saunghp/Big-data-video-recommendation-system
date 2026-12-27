import Box from "@mui/material/Box";
import Typography from "@mui/material/Typography";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Privacy",
  description: "What this site saves about you, and for how long",
};

const parts = [
  {
    title: "What is saved",
    text: "The movies you like or hide, when you did it, the recommendations made from them, and the time of your last visit. Nothing is saved until your first like or “Not interested”.",
  },
  {
    title: "What is not saved",
    text: "Your name, email address and location. There is no account. Images come from TMDB, and trailers from YouTube once you press Play, so those services can see that your browser asked for them.",
  },
  {
    title: "The cookie",
    text: "One cookie holds a random code, so that this browser finds your choices again. The database only holds a scrambled copy of the code. If you clear your cookies, nobody can get back to your choices, and they are deleted after 90 days.",
  },
  {
    title: "How long it is kept",
    text: "Until you delete it, or until you have not visited for 90 days.",
  },
  {
    title: "Deleting it",
    text: "Choose “Reset choices” on the “My likes” page. Your choices and recommendations are removed at once. Two copies take longer: the message queue keeps each like for about a day, and if you have liked 20 or more movies, they stay in the files of the last two training runs, normally for up to two days. Neither is used to show you anything.",
  },
];

export default function PrivacyPage() {
  return (
    <Box sx={{ maxWidth: "65ch" }}>
      <Typography variant="h2" component="h1" sx={{ mb: 4 }}>
        Privacy
      </Typography>
      {parts.map(({ title, text }) => (
        <Box key={title} component="section" sx={{ mb: 3.5 }}>
          <Typography component="h2" sx={{ fontSize: 18, fontWeight: 650, mb: 0.5 }}>
            {title}
          </Typography>
          <Typography color="text.secondary" sx={{ lineHeight: 1.6 }}>
            {text}
          </Typography>
        </Box>
      ))}
    </Box>
  );
}
