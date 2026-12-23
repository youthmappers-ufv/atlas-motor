// Prancha 8 — Área rural: comunidades, localidades, fazendas e sítios (estradas: prancha 2).
(
  node({{bbox}})[place~"^(hamlet|isolated_dwelling|locality|farm)$"];
  nwr({{bbox}})[place=farm];
  nwr({{bbox}})[landuse=farmyard];
);
