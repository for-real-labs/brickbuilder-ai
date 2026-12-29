// Match the local finish codes in backend/src/utils/supplier_colors.py.
export const supplierMaterials = `0 !COLOUR Egg_White CODE 60027 VALUE #EFDBB2 EDGE #333333
0 !COLOUR Army_Green CODE 60041 VALUE #555631 EDGE #333333
0 !COLOUR Pink_Purple CODE 60064 VALUE #DECDE7 EDGE #333333
0 !COLOUR Light_Slate_Gray CODE 60056 VALUE #CBD3EB EDGE #333333
0 !COLOUR Pale_Gray CODE 60092 VALUE #D9D9D6 EDGE #333333
0 !COLOUR Cool_White CODE 60091 VALUE #FFFFFF EDGE #333333
0 !COLOUR Bright_Pearl_Gold CODE 60037 VALUE #D9963F EDGE #333333 PEARLESCENT`;

export function applyCatalogColor(source: string, color: number) {
  // Previously packed assets predate the local finishes.
  const material = supplierMaterials.split('\n').find(line => line.includes(` CODE ${color} `));
  const extra = material && !source.includes(material) ? material + '\n' : '';
  return source.replace(/^1 16 /m, `${extra}1 ${color} `);
}
