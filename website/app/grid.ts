/** Cards in one to three columns, for search results and "My likes". */
export const grid = {
  display: "grid",
  gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr", md: "1fr 1fr 1fr" },
  columnGap: 2.5,
  rowGap: 4,
};
export const GRID_SIZES = "(max-width: 600px) 100vw, (max-width: 900px) 50vw, 380px";
