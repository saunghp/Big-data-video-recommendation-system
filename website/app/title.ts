/** Hides alternative titles at the end, such as "(a.k.a. ID4)". For display only: search uses the full title. */
export function shortTitle(title: string) {
  return title.replace(/(\s*\((?:[^()]|\([^()]*\))*\))+$/, "") || title;
}
