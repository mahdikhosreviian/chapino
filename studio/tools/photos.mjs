import { writeFile, mkdir } from "node:fs/promises";
import catalogPhotos from '../catalog-photos.json' with { type: 'json' };
// Free photos under https://unsplash.com/license . Keep attribution with the files.
const photos = {
  press: ["1503694978374-8a2fa686963a", "Tzm3Oyu_6sk", "bank_phrom"],
  color: ["1715154470884-1c2be0b0129f", "eWuUwZWuWvE", "tinkerman"],
  paper: ["1581079289196-67865ea83118", "PtabTe6iJ_8", "kommumikation"],
  "business-card": ["1718670013921-2f144aba173a", "6nEQKmu0tFo", "juliantong"],
  "letterhead-envelope": [
    "1567794636765-5e4869f627e1",
    "iZCHv8ViRdw",
    "dreamcatchlight",
  ],
  "brochure-flyer": ["1658863025658-4a259cc68fc9", "NmSPbe0bDtc", "2hmedia"],
  "magazine-yearbook": [
    "1529651737248-dad5e287768e",
    "ebvCsRypmxM",
    "renataadrienn",
  ],
  "cardboard-box": ["1617825295690-28ae56c56135", "xudcDDtjY2c", "danesvg"],
  "promotional-pen": ["1585336261022-680e295ce3fe", "d_eLSvL4v9w", "liviu_c"],
  ...catalogPhotos,
};
await mkdir("public/photos", { recursive: true });
await writeFile(
  "public/photos/credits.txt",
  "https://unsplash.com/license\n\n" +
    Object.entries(photos)
      .map(
        ([name, [, id, author]]) =>
          `${name}.webp — @${author} — https://unsplash.com/photos/${id}`,
      )
      .join("\n"),
);
const queue = Object.entries(photos).map(([name, [src]], i) => async () => {
    if (process.argv.length > 2 && !process.argv.slice(2).includes(name)) return;
    const res = await fetch(
      `https://images.unsplash.com/photo-${src}?fm=webp&fit=crop&w=${i < 3 ? 1680 : 680}&h=${i < 3 ? 1040 : 470}&q=86`,
    );
    if (!res.ok || !res.headers.get("content-type").includes("image/webp")) {
      console.error(name, res.status, res.headers.get("content-type"));
      process.exitCode = 1;
      return;
    }
    const bytes = new Uint8Array(await res.arrayBuffer());
    await writeFile(`public/photos/${name}.webp`, bytes);
    console.log(name, bytes.length);
  });
await Promise.all(Array.from({length: 5}, async () => {
  while (queue.length) await queue.shift()();
}));
