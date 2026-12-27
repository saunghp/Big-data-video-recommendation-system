import Link from "@mui/material/Link";
import Typography from "@mui/material/Typography";
import BackButton from "../../back-button";

export default function DemoNotFound() {
  return (
    <>
      <BackButton />
      <Typography variant="h2" component="h1" sx={{ mb: 1 }}>
        Demo profile not found
      </Typography>
      <Typography>
        <Link href="/">Go to the home page</Link>
      </Typography>
    </>
  );
}
