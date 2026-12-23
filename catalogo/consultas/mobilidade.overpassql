// Prancha 7 — Mobilidade e acessibilidade: pontos de ônibus, rodoviária, táxi, estacionamentos, calçadas, travessias, rampas.
(
  node({{bbox}})[highway=bus_stop];
  node({{bbox}})[public_transport=platform];
  nwr({{bbox}})[amenity~"^(parking|bicycle_parking|bus_station|taxi)$"];
  way({{bbox}})[footway=sidewalk];
  nwr({{bbox}})[highway=crossing];
  node({{bbox}})[kerb];
);
