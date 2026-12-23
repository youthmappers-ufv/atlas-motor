// Prancha 6 — Meio ambiente: vegetação, áreas úmidas e áreas protegidas (água: prancha 10).
(
  nwr({{bbox}})[natural~"^(wood|wetland)$"];
  nwr({{bbox}})[landuse=forest];
  nwr({{bbox}})[leisure=nature_reserve];
  nwr({{bbox}})[boundary~"^(protected_area|national_park)$"];
);
