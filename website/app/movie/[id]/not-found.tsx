import Link from "@mui/material/Link";
import Typography from "@mui/material/Typography";
import BackButton from "../../back-button";

export default function MovieNotFound() {
  return (
    <>
      <BackButton />
      <Typography variant="h2" component="h1" sx={{ mb: 1 }}>
        Movie not found
      </Typography>
      <Typography>
        Search for another movie, or <Link href="/">go to your picks</Link>.
      </Typography>
    </>
  );
}
