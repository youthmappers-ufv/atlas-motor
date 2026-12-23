# Mudanças do atlas-motor

Versionamento semântico, `vMAIOR.MENOR.CORREÇÃO`:

- **CORREÇÃO** (v1.2.0 → v1.2.1): conserto sem mudança de comportamento esperado.
- **MENOR** (v1.2 → v1.3): compatível. Novos indicadores, temas no catálogo, scripts. O município atualiza só a versão (`scripts/atualizar_motor.py`).
- **MAIOR** (v1 → v2): exige mudança nos repositórios dos municípios (formato do `atlas.toml`, do `temas.toml`, dos dados ou dos textos). A entrada diz o que fazer.

**Pré-lançamento (`v0.y.z`).** Enquanto o motor não é lançado oficialmente, qualquer versão MENOR pode exigir mudança nos municípios; a entrada diz quando. **`v1.0.0` é o lançamento oficial**, e só a partir dele vale a garantia de compatibilidade dentro da mesma versão MAIOR. Critérios propostos para o lançamento, a confirmar pela coordenação:

- licença definida e repositórios públicos no GitHub;
- CI verde no GitHub (testes do motor e verificação, atualização e publicação de um município);
- primeiro atlas de Rio Paranaíba publicado pelo workflow no GitHub Pages do próprio repositório, com pelo menos uma base oficial carregada (INEP);
- `novo_local.py` usado para um segundo município, de ponta a ponta.

Cada versão é uma tag no `main`, criada só com o workflow *Testes do motor* verde. Os municípios escolhem quando atualizar; uma edição publicada continua reproduzível com a versão que a gerou.

As duas primeiras versões foram numeradas inicialmente como v1.0 e v1.1 e renumeradas para v0.1.0 e v0.2.0 antes de qualquer publicação.

## v0.16.2 — 2026-12-23

**Ao atualizar o município:** nada além da versão do motor.

- **Publicação resistente a falha na instalação do TinyTeX.** O workflow *Publicar atlas* agora se identifica na consulta que o Quarto faz ao GitHub (sem isso, a consulta caía no limite anônimo e a publicação parava com erro 403) e tenta a instalação até quatro vezes.

## v0.16.1 — 2026-12-23

**Ao atualizar o município:** nada além da versão do motor.

- **Workflows no Node 24.** `actions/checkout` v7, `actions/setup-python` v7 e `actions/upload-artifact` v7 substituem versões feitas para o Node 20, que o GitHub está aposentando. O que os workflows fazem não muda.

## v0.16.0 — 2026-12-23

**Ao atualizar o município:** rode `python ../atlas-motor/scripts/baixar_bases.py` (sem `--base`, baixa todas as bases do país) e confira o resultado antes do commit. Sem as bases novas, as pranchas de Meio ambiente, Hidrografia, Área rural, Cultura e Comércio avisam que a base não foi carregada; quem não quiser a comparação declara `referencia = "interno"` no `temas.toml`. Releia também os textos das pranchas 6 e 8: água e estradas saíram delas (veja *Pranchas*).

**Qualquer cidade do mundo**

- `novo_local.py` cria o atlas pelo código IBGE (`--ibge`), pela relação do OSM (`--relacao`) ou pelo nome (`--nome --pais PT`). Com mais de um município de mesmo nome, lista os candidatos. País, região, sede e Wikidata vêm do OpenStreetMap.
- `atlas.toml` aceita `pais`, `regiao`, `codigo_oficial` e `regiao_osm`. `uf` e `ibge` só são exigidos no Brasil.
- `catalogo/programa.toml` reúne autoria, instituição, coordenação e hashtags de quem faz os atlas. Outro grupo usa `novo_local.py --programa <arquivo>`.
- As bases têm país: fora do Brasil, os temas que dependem de base brasileira saem só com o OpenStreetMap. `baixar_bases.py` sem `--base` baixa as que valem no país.
- O contorno da região para o encarte vem do OpenStreetMap fora do Brasil. Nomes em japonês, chinês e coreano saem certos nos mapas e no PDF, se houver uma fonte instalada com essas letras.
- Os textos continuam só em português.

**Bases novas, todas por download automático**

- `bc250` (IBGE): cursos d'água com nome, comparados por nome na Hidrografia.
- `cnuc` (MMA): unidades de conservação com área no município, comparadas por nome no Meio ambiente. Sem nenhuma, a prancha diz que a base foi consultada e não tem itens ali.
- `cnefe`: além dos endereços, contagens de estabelecimentos agropecuários, religiosos e de outras finalidades por setor censitário, para Área rural, Cultura e Comércio.
- `perfil`: população (IBGE no Brasil, Wikidata nos demais países) para o quadro do município na prancha 1.
- `pam` (IBGE) e `worldcover` (ESA, mundial): área plantada por cultura e cobertura do solo por satélite, ao lado da área já desenhada no OpenStreetMap, em Uso do solo.
- `aneel`: usinas em operação somadas por fonte, em Infraestrutura.
- Fonte sem nada para o município é aviso, não falha.

**Mapas**

- Classes de cor em quase todos os temas, para áreas, linhas e pontos, no PDF e no site. A legenda só traz as classes que aparecem, e a prancha ganhou uma tabela de objetos por classe. Uma regra `"!name"` casa quando a etiqueta falta.
- A legenda saiu de cima do mapa para uma faixa abaixo dele. Os nomes não se sobrepõem mais, os símbolos encolhem quando são muitos, a escala usa números redondos e municípios compridos cabem na página.
- **Pavimento** (Sistema viário): mapa e tabela de vias pavimentadas, sem pavimento e sem informação. É uma *vista*, um mapa a mais com outras classes, que qualquer tema pode ter (`[[tema.vista]]`).
- **Densidade** (Edificações): objetos por km², em quadrículas (`densidade = true`).
- **Gráfico de área por classe** (Uso do solo): satélite e OpenStreetMap lado a lado; sem a base do satélite, só o OpenStreetMap.

**Pranchas**

- **Sem repetição.** As estradas saíram da Área rural (ficam no Sistema viário), e rios, nascentes e represas saíram do Meio ambiente (ficam na Hidrografia, e ao fundo do mapa como referência). As áreas úmidas ficam só no Meio ambiente. Logradouros mede a extensão com nome, e não mais o pavimento. A regra é `excluir`, no catálogo; vale também para retratos antigos, então a série de *O mapa em números* continua comparável. **Os totais dessas pranchas mudam.**
- Partes novas: perfil do município, objetos por classe, "O que falta mapear", quadros de contexto, conferência em campo e calendário de eventos (as duas últimas, dos CSVs em `dados/curados/`). Sem dado, a parte não aparece.
- Prancha nova nasce com um texto-modelo (`_gerado/<tema>/abertura.md`), marcado como não conferido até a equipe registrar `revisado = "AAAA-MM-DD"` no `temas.toml`.
- Nas comparações por setor, setores sem itens nas duas fontes saíram da tabela, e a conta de setores abaixo da metade considera só os que têm itens na base.

## v0.15.1 — 2026-12-23

**Ao atualizar o município:** rode `python ../atlas-motor/scripts/baixar_bases.py --base cnes` e confira os nomes antes do commit.

- **CNES sem nome de profissional.** `baixar_bases.py --base cnes` gravava o nome fantasia como vinha, e consultório de pessoa física costuma levar o nome de quem atende. Agora fica só a descrição genérica ("CONSULTORIO ODONTOLOGICO"), e o script diz em quantos cortou. Na dúvida, um nome comercial de pessoa física também sai. Unidades públicas e entidades com nome de homenageado não mudam.
- **`validar.py` avisa** quando um CSV tem consultório ou clínica com "Dr." ou "Dra." no nome.

## v0.15.0 — 2026-12-23

**Ao atualizar o município:** rode `python ../atlas-motor/scripts/baixar_bases.py --base suas --base cnes` (cerca de 73 MB no cache) e confira o resultado antes do commit. Sem a base, a prancha de Assistência social continua saindo só com o OpenStreetMap e avisa que a base não foi carregada; quem não quiser a comparação declara `referencia = "interno"` no `temas.toml`.

- **Censo SUAS na prancha de Assistência social.** `baixar_bases.py --base suas` baixa a edição de 2025 (MDS) e grava CRAS, CREAS, centros de convivência e unidades de acolhimento para pessoas idosas do município, com nome, tipo, endereço e coordenada. A comparação é por itens. Coordenadas que perderam a vírgula decimal na base são recuperadas quando caem na caixa do município.
- **Localização protegida.** As unidades de acolhimento de outros públicos (crianças e adolescentes, mulheres em situação de violência, entre outros) nunca são gravadas. Telefone, e-mail e a planilha de trabalhadores também ficam de fora.

- **Correções.**
  - Nomes em alfabeto não latino deixaram de ser tratados como iguais: antes viravam texto vazio e davam falso acerto na completude.
  - `baixar_bases.py --base cnes` para com um erro claro quando o código do município não existe (a API ignora o filtro e devolvia o país inteiro).
  - A lista do CNES podia ficar só com a primeira página (20 estabelecimentos) quando a API devolvia vazia a página seguinte: o fim da lista agora é confirmado, e o script avisa quando o total muda. **Baixe o CNES de novo** se o `fonte.toml` disser 20 estabelecimentos ou um múltiplo de 20.
  - A área mapeada conta só a parte dentro do município; matas e represas que passam da divisa entravam inteiras. O valor pode cair um pouco nesta versão. Áreas sobrepostas ainda contam mais de uma vez.
  - Localização e limites inclui a sede marcada como `place=city`, e `novo_local.py` dimensiona o recorte da sede pela população.
  - Mobilidade e acessibilidade busca também estacionamentos, bicicletários, rodoviária e pontos de táxi (entram no próximo retrato do OSM).
  - *Como o atlas é feito* sai com as bases, a distância e as hashtags do próprio município, em vez de um texto fixo.

## v0.14.0 — 2026-11-12

**Ao atualizar o município:**

1. Para o encarte de localização nos mapas do município, rode `python ../atlas-motor/scripts/baixar_bases.py --base uf` (contorno do estado, poucos KB, em `dados/oficiais/uf/`). Sem ele, só os mapas da sede levam encarte.
2. Nada mais muda nos arquivos do município. O capítulo *Mapa geral* entra sozinho no livro, depois de *Como o atlas é feito*.

- **Mapa geral** (só no site). Capítulo novo com todas as pranchas num mapa só: um painel de camadas, uma por prancha, que o leitor marca ou desmarca. Abrem marcados os temas de pontos; os arquivos maiores, com o tamanho indicado no painel, só são baixados quando a camada é marcada. A ordem de desenho é fixa (áreas, linhas, pontos). A ficha de cada objeto leva à prancha do tema. As camadas vêm de `_gerado/downloads/mapa-geral.json`, escrito por `construir.py`. No PDF, o capítulo diz onde o mapa está.
- **O que falta no mapa, no mapa geral.** Nos temas com base oficial, uma segunda linha no painel liga a comparação: itens só na base oficial, numerados como na tabela da prancha (modo `itens`), faces cujo nome não está no mapa (`nomes`) ou setores na cor da razão (`contagem`).
- **Atalhos para o editor do OpenStreetMap.** As fichas dos mapas interativos ganham *Editar* (abre o iD no objeto) e, nos itens só na base oficial, *Mapear aqui* (abre o iD na coordenada). As tabelas *Só na base oficial* e *Só no OpenStreetMap* ganham a coluna *No editor*, no site e no PDF. Nada é copiado da base oficial: o atalho só leva ao lugar a conferir.
- **Classes de cor num tema** (`[[tema.classe]]`: `rotulo`, `cor`, `filtro`). O mapa do tema pinta cada área pela primeira classe cuja regra casa, com legenda por classe, no PDF e no site; o que não casa fica na cor do tema ("Outros usos"). O catálogo traz as classes do *Uso do solo e agricultura* (lavoura, café e outras perenes, pastagem, mata, silvicultura, sede de fazenda, área urbana, indústria e mineração); o município pode trocá-las no `temas.toml`. Nos mapas de áreas, as maiores são desenhadas primeiro.
- **Grade de coordenadas e encarte de localização** em todos os mapas do PDF: linhas de latitude e longitude com os valores nas bordas (passo de 5 minutos no município e 30 segundos na sede, conforme a extensão) e, no canto inferior direito, a sede dentro do município ou o município dentro do estado. `baixar_bases.py --base uf` baixa o contorno do estado da API de malhas do IBGE.
- **Correção.** No mapa interativo das pranchas, os pontos com nome saíam com o preenchimento quase transparente (o estilo das linhas e áreas era aplicado também aos pontos).

## v0.13.0 — 2026-11-12

**Ao atualizar o município:**

1. Baixe o retrato de novo (`python ../atlas-motor/scripts/baixar_osm.py`): vias e rios passam a ser cortados no limite do município, e o validador recusa as linhas antigas, que saíam dele.
2. No `.github/workflows/atualizar-dados.yml`, acrescente `actions: write` em `permissions` (texto em `modelo-local/`), para o PR mensal de dados disparar o *Verificar* sozinho.
3. Nas bases oficiais cujo tema é mais largo que a base, declare `filtro_osm` no `fonte.toml` (ex.: `["amenity=school|kindergarten|childcare"]` no INEP): [Duas fontes](docs/duas-fontes.md).
4. Para as comparações novas, rode `python ../atlas-motor/scripts/baixar_bases.py` (CNES, setores, CNEFE e faces de logradouro) e confira o resultado antes do commit: [Duas fontes](docs/duas-fontes.md).
5. Pranchas que incluem partes em separado: `legenda` fica vazia (a legenda vai dentro do mapa) e há partes novas (`interativo`, `comparacao-municipio`, `comparacao-sede`, `resumo`, `so-osm`): [Pranchas](docs/pranchas.md).

- **Duas fontes.** Nos temas com base oficial, a prancha mostra o OpenStreetMap e, em seguida, a comparação: mapa com itens nas duas fontes, só no OpenStreetMap e só na base oficial (numerados como na tabela), quadro-resumo com a cobertura do mapa, tabela dos itens só na base (com o motivo provável) e dos objetos só no OpenStreetMap, e as duas fontes citadas com suas datas. Um arquivo de comparação por tema (`<tema>-comparacao.geojson` e `.csv`) alimenta o PDF, o site e os downloads. A página inicial ganha a síntese por prancha.
- **Três modos de comparação** (`comparacao` no `fonte.toml`): por itens (INEP, CNES), por contagem em setores censitários (CNEFE × edificações, mapa em cinco classes da razão) e por nomes (logradouros da Base de Faces do IBGE × nomes de via). Edificações e Logradouros passam a ter base de referência no catálogo (`cnefe` e `faces`).
- **`scripts/baixar_bases.py`**: baixa e prepara CNES, malha de setores, CNEFE e faces de logradouro a partir do `atlas.toml`, guardando só o recorte do município e sem dados pessoais; originais em cache fora do repositório.
- **Mapa interativo no site** (Leaflet), com as camadas do tema e da comparação e a ficha de cada objeto; os mapas estáticos continuam, e são os do PDF.
- **Catálogo:** nove temas novos (10 Hidrografia, 11 Uso do solo e agricultura, 12 Edificações, 13 Logradouros e endereços, 14 Bairros, distritos e povoados, 15 Comércio e serviços, 16 Assistência social, 17 Infraestrutura e saneamento, 18 Agroindústria e armazenagem); Meio ambiente passa a mapa de áreas.
- **Mapa de áreas** (`mapa = "areas"`) e relações multipolígono do OpenStreetMap como áreas (antes viravam um ponto); indicadores `areas` (hectares e proporção do município) e `linhas` (km e km com nome).
- **O mapa em números:** capítulo novo com os objetos por prancha nos últimos retratos versionados, recalculados com o método da edição.
- **Vias e rios cortados no limite** do município; a via que o atravessa em mais de um trecho vira `MultiLineString`. O comprimento de vias deixa de contar o que está fora.
- **Completude:** a distância é medida até o objeto (zero se a coordenada oficial cai dentro do polígono), e não até o centro dele.
- **Mapas:** legenda dentro do mapa, só do que aparece nele; nomes dos objetos no mapa da sede quando são poucos.
- **PDF:** figuras numeradas em sequência no atlas inteiro; mapa com até metade da altura da página; links de download com o endereço completo.
- **Formato:** números e datas no padrão brasileiro; rótulos por extenso no lugar de C_t e Q_t; texto vindo dos dados escapado nas tabelas.
- **Versão mostrada:** a edição mensal, que sai da `main`, deixa de aparecer como "Versão main"; a data da edição é a do tema ativo com dados mais antigos.
- `baixar_osm.py` não aceita resposta de servidor Overpass atrasado (base mais velha que `overpass.atraso_max_horas`, padrão 24) se outro estiver em dia; sem nenhum em dia, usa a mais recente e avisa.
- `baixar_osm.py` baixa os temas ativos e os de fundo dos mapas (`--todos` inclui os planejados); o validador avisa se faltar o fundo.
- **CI:** o PR mensal de dados dispara o *Verificar* no próprio ramo; bibliotecas em versão fixa (`requirements.txt`); ação de publicação fixada por commit.
- Site: descrição, Open Graph e ícone. Saída dos scripts em UTF-8 também no Windows com redirecionamento.

## v0.12.0 — 2026-10-22

**Ao atualizar o município:** no `atlas.toml`, em `[publicacao]`, acrescente `coordenacao_orcid` e `doi` (texto em `modelo-local/atlas.toml`; `doi` fica vazio até o primeiro DOI) e rode `python ../atlas-motor/scripts/citacao_repositorio.py`, que regrava `CITATION.cff`, `.zenodo.json` (só município público), badges e "Como citar". Commit dos arquivos antes de criar o próximo release.

- DOI e ORCID. `publicacao.doi` (DOI conceito do Zenodo) entra na referência ABNT ("DOI: …" antes de "Disponível em", como imprime o biblatex-abnt), no BibLaTeX (`doi`), no badge e no `CITATION.cff`; `publicacao.coordenacao_orcid` entra no `CITATION.cff` e no Zenodo. O validador confere o formato do DOI e o dígito verificador do ORCID.
- `.zenodo.json` nos municípios públicos (tipo *dataset*, licença `odbl-1.0`, relação com o DOI do motor). Causa: o primeiro release de Rio Paranaíba falhou no Zenodo com "Citation metadata load failed"; o `CITATION.cff` é válido, mas a lista de licenças vira `license: {id: [...]}`, e o registro aceita uma só. O validador recusa `.zenodo.json` com lista de licenças ou JSON inválido.
- `scripts/citacao_repositorio.py`: gera `CITATION.cff`, `.zenodo.json`, badges e "Como citar" a partir do `atlas.toml` (usado pelo `novo_local.py` e para atualizar municípios existentes); o modelo deixa de ter `CITATION.cff` fixo.
- Motor: ORCID no `CITATION.cff`, DOI conceito (`10.5281/zenodo.23573341`) no `CITATION.cff`, no badge e nas citações do README.

## v0.11.0 — 2026-10-22

**Ao atualizar o município:** no `.github/workflows/publicar.yml`, acrescente a entrada `release` do botão e a linha `release: ${{ inputs.release || false }}` na chamada ao motor (texto atual em `modelo-local/`; mantenha o horário próprio do município). Sem isso o workflow continua funcionando, mas o release à mão fica indisponível. Na seção "Edições do atlas" do CONTRIBUTING, troque o parágrafo pelo do modelo.

- *Publicar atlas*: o release com o PDF (e, com o Zenodo ligado, o DOI) sai sozinho só com tag de versão maior (`vX.0.0`, a partir da `v1.0.0`), a mesma regra do motor (`scripts/notas_versao.py`); as demais tags `v*` publicam a edição sem release. Release à mão: *Run workflow* com a tag em `versao` e `release` marcado (recusa o que não for tag). Antes, toda tag `v*` criava release, e em Rio Paranaíba, com o Zenodo ligado, cada uma geraria um DOI.

## v0.10.1 — 2026-10-22

**Ao atualizar o município:** troque `@book` por `@dataset` na entrada BibLaTeX da seção "Como citar" do README.

- Citação dos atlas em BibLaTeX como `@dataset` (antes `@book`), o mesmo tipo do `CITATION.cff`: o atlas são mapas e dados abertos. Com o estilo `abnt` do biblatex-abnt, a referência impressa não muda.
- "Como citar" no README do motor, com a referência ABNT e a entrada `@software`. O estilo `abnt` ignora o campo `version`; a versão vai em `edition` ("Versão vX.Y.Z"), que ele imprime logo após o título, como pede a NBR 6023 para programa de computador. Um teste confere versão e ano com `VERSAO` e `CITATION.cff` a cada lançamento.

## v0.10.0 — 2026-10-22

**Ao atualizar o município:** acrescente a fileira de badges logo abaixo do título do README. Para gerá-la, da pasta do município: `python -c "import sys, tomllib; sys.path.insert(0, '../atlas-motor/scripts'); from novo_local import linha_badges; print(linha_badges(tomllib.load(open('atlas.toml', 'rb')), 'youthmappers-ufv'))"`. Num município novo, o `novo_local.py` já a põe.

- Badges nos READMEs. Motor: versão (última tag), testes, licenças, Python, Quarto e documentação. Município público: site, *Publicar atlas*, *Verificar*, data dos dados do OSM, completude, versão do motor, edição (último release) e licenças; os de dados, completude e motor leem o atlas publicado (`_gerado/badges/*.json`, no formato *endpoint* do shields.io), não o repositório. Município privado: só os do GitHub Actions e fixos (o shields.io não lê repositório privado); o da versão do motor é trocado pelo `atualizar_motor.py`.
- Workflow *Release* do motor: release no GitHub com as notas do CHANGELOG (`scripts/notas_versao.py`). Sai sozinho só com a tag de versão maior (`vX.0.0`, a partir da `v1.0.0`); as demais, à mão (*Run workflow*). Preparado para o DOI do Zenodo (passos em `docs/configuracao-github.md`).

## v0.9.0 — 2026-10-22

**Ao atualizar o município:** acrescente o `CITATION.cff` e a seção "Como citar" do README (modelos em `modelo-local/`, com os marcadores preenchidos pelo `novo_local.py` num município novo); sem o `CITATION.cff`, o validador avisa.

- Citação também em BibLaTeX: no site, abaixo da referência ABNT, a entrada para copiar e o arquivo `atlas-<slug>.bib` para baixar. Com o estilo `abnt` do biblatex-abnt, a entrada dá a mesma referência (coordenação como editor com `editortype = coordinator`, que imprime "(coord.)"); conferido compilando o `.bib` gerado. O PDF continua só com a ABNT.
- Citação nos repositórios: `CITATION.cff` (botão *Cite this repository* do GitHub; tipo dataset, coordenação e programa como autores, licenças ODbL, CC BY 4.0 e MIT) e seção "Como citar" no README, com ABNT e BibLaTeX, geradas pelo `novo_local.py` com as mesmas funções da citação do site. O validador avisa se o `CITATION.cff` faltar ou não bater com o `atlas.toml` (título, coordenação).

## v0.8.0 — 2026-10-22

**Ao atualizar o município** (opcional): na página inicial (`atlas/index.qmd`), em "Como usar e citar", acrescente `Para citar o atlas (ABNT):` seguido de `{{< include _gerado/citacao.md >}}` (texto atual em `modelo-local/atlas/index.qmd`). Rio Paranaíba e São Gotardo têm a citação escrita à mão, para valer já na v0.7.0; troquem pelo include.

- Coordenação na autoria: `publicacao.coordenacao` (opcional) no `atlas.toml` põe o nome de quem coordena como primeiro autor, com "(coordenação)", na página inicial e na capa do PDF, e no rodapé ("Coordenação: …"). O validador recusa o campo vazio. Versões anteriores do motor ignoram o campo.
- Citação do atlas no formato da ABNT (NBR 6023:2018), gerada em `_gerado/citacao.md`: entrada pela coordenação ("SMARZARO, Rodrigo (coord.)") ou, sem ela, pela autoria; ano dos dados do OSM; endereço do site (sem ele, no município só com artefato).
- O PDF com a versão no nome (`atlas-<slug>-<versão>.pdf`) passa a ser feito só para as edições numeradas e o release; antes, ia também para a raiz do site como `atlas-<slug>-main.pdf`, uma cópia idêntica do `atlas-<slug>.pdf`. A cópia que já está no `gh-pages` não some sozinha (o workflow preserva os arquivos existentes).
- `scripts/preparar_base.py`: converte uma base oficial como baixada do órgão (formato `inep`: Catálogo de Escolas, lista detalhada) para `dados/oficiais/<base>/`, com o `fonte.toml`: filtra o município e as escolas paralisadas, tira telefone e colunas não usadas, aceita vírgula ou ponto e vírgula, UTF-8 ou Latin-1 e vírgula decimal, e lista itens sem coordenada ou fora da área. Roda direto do clone do motor, em qualquer versão declarada pelo município.
- Completude: a semelhança de nomes passa a considerar também as palavras distintivas (sem as genéricas, como "escola", "municipal", "colégio", e sem as do nome do município). Um nome contido no outro vale 0,95: "Alegria de Saber" (OSM) corresponde a "INSTITUTO EDUCACIONAL EQUIPE SG - ALEGRIA DE SABER" (INEP). A distância máxima não muda. Efeito: São Gotardo, educação, C_t de 13,3% para 16,7%; Rio Paranaíba sem mudança.
- Botão "Baixar o atlas completo em PDF" no site, na página inicial (dentro do trecho gerado `_gerado/edicao.md`, que os municípios já incluem) e na página "Dados para download"; o ícone que o Quarto põe na barra lateral passava despercebido. Não aparece no PDF. As notas do release passam a vir de `_gerado/notas.md` (só a versão e a data), porque o `edicao.md` agora tem o botão.
- Lacunas com motivo provável: cada item da base oficial sem correspondente no mapa ganha, na prancha (coluna nova na tabela de lacunas) e em `indicadores.py`, o motivo provável, para orientar a conferência: sem coordenada (e, se houver, o objeto do OSM de mesmo nome), coordenada fora do município, nome semelhante no OSM mas longe, objeto perto já pareado com outro item, objeto perto sem nome, objeto perto com nome diferente ou nada mapeado por perto. Conferido com os casos já levantados à mão nos dois municípios (Paulo Freire, Tancredo Neves, Joana Darc, José Luiz de Araújo, Colégio Dimensão). A completude não muda.
- `novo_local.py` falhava num clone novo do motor: a pasta vazia `modelo-local/atlas/pranchas/` não é guardada pelo Git; o script passa a criá-la. Afeta só a criação de município (os workflows não usam o script); a correção vale assim que o clone do motor for atualizado.
- Testes no CI: o teste do gancho de pre-push usa o validador do motor atual, sem depender das tags (o checkout do CI não as baixa).

## v0.7.0 — 2026-10-22

**Exige mudança nos municípios que têm a pasta `tema/`** (pré-lançamento):

1. `python ../atlas-motor/scripts/atualizar_motor.py --versao v0.7.0`;
2. `git mv tema identidade` (o validador acusa erro enquanto a pasta antiga existir);
3. no `README.md` e no `CONTRIBUTING.md` do município, troque `tema/` por `identidade/` (texto atual em `modelo-local/`).

Pranchas e textos existentes não mudam: o include `_gerado/<tema>.md` continua gerando a prancha inteira.

- **Pasta da identidade visual:** `tema/` passa a `identidade/` (o nome antigo se confundia com os temas das pranchas); `scripts/tema.py` passa a `scripts/identidade.py` e gera `identidade.tex`.
- **Pranchas em partes:** além de `_gerado/<tema>.md`, o motor gera `_gerado/<tema>/{mapa-municipio,mapa-sede,legenda,indicadores,lacunas,fonte}.md`, para a equipe montar a prancha com texto, seções e figuras próprias entre as partes.
- **Catálogo:** `cor`, `mapa` (`pontos` | `linhas`) e `indicadores` (`servico`, `vias`) de cada tema passam do código para `catalogo/temas.toml`; um tema novo deixa de exigir código. O município pode trocá-los no próprio `temas.toml` e nas pranchas próprias. O validador confere os valores.
- PDF: moldura dos quadros (callouts) nas cores da identidade.
- **Documentação** de uso e manutenção em `docs/` (guia do município, pranchas, novos temas, identidade visual, referência, manutenção, solução de problemas) e modelo de issue para propor tema novo.

## v0.6.0 — 2026-10-22

Compatível com v0.5.1: `atualizar_motor.py --versao v0.6.0`. Sem `tema/`, o atlas usa a identidade do programa.

- **Identidade visual por `_brand.yml`**, fonte única de cores, fontes e logos para o site e o PDF. Tema padrão do programa em `livro/_brand.yml` (com o logo em `livro/marca/`); o município troca a identidade com `tema/_brand.yml` e os logos ao lado (instruções em `modelo-local/tema/LEIAME.md`).
- PDF (LaTeX) no padrão visual dos documentos do programa: capa em faixas com os logos do tema, títulos sem serifa com filete, faixa de "Pranchas" sem página própria, cabeçalho, listas, tabelas e legendas nas cores do tema, texto sem serifa. `scripts/tema.py` gera o `tema.tex` do `_brand.yml`, com fontes de reserva se a do tema não estiver instalada.
- Site: tema `[cosmo, brand, estilo.scss]`; o `estilo.scss` deixa de fixar as cores do programa (elas anulavam o `_brand.yml`).
- Validador: `tema/` com cores inválidas, logos citados que não existem ou imagem com extensão trocada (ex.: JPEG chamado `.png`).
- `requirements.txt`: PyYAML (para ler o `_brand.yml` na construção). CI: Quarto 1.10.18 fixado e fonte Source Sans 3 instalada para o PDF.

## v0.5.1 — 2026-10-21

Correção: `atualizar_motor.py --versao v0.5.1`.

- `construir.py` omite o `site-url` do livro quando não há endereço (`hospedagem = "artefato"` com `url` vazio); com a v0.5.0, o Quarto recusava o projeto e o site não era gerado.

## v0.5.0 — 2026-10-21

**Exige mudança nos municípios** (pré-lançamento). O município passa a ser repositório **público** e publica o próprio site no GitHub Pages; o repositório de saída compartilhado (`youthmappers-ufv/atlas`) deixa de ser usado.

- `publicar.yml` publica no `gh-pages` do próprio município, com o token do workflow (sem chave de deploy nem segredo); edições numeradas em `edicoes/<tag>/`. Com `publicacao.hospedagem = "artefato"`, nada é publicado (repositório privado, ou hospedagem em outro lugar).
- `[publicacao]` do `atlas.toml`: saem `ativa`, `url_base` e `repositorio`; entram `hospedagem` (`"pages"` ou `"artefato"`), `url` (endereço do site) e `dominio` (opcional, domínio próprio). O validador acusa as chaves antigas.
- `construir.py`, `validar.py` e `baixar_osm.py` rodam na versão do motor declarada pelo município: se o motor ao lado estiver em outra versão, a declarada é extraída da tag para `~/.cache/atlas-motor/` e roda no lugar (`--motor-atual` usa o motor da pasta).
- `scripts/instalar_ganchos.py`: gancho de pre-push que roda o validador antes de cada envio.
- Validador: acusa telefone em dado curado e linha de CSV com mais valores que colunas (antes quebrava).
- Modelo de município para repositório público: regra de dados públicos no `CONTRIBUTING.md`, avisos nos modelos de issue e PR, `LICENCAS.md`. `novo_local.py` preenche `hospedagem` e `url` (`--organizacao`, `--privado`).
- Saem do motor o registro de pesquisa (`pesquisa/`), a estratégia das instâncias, `metricas_motor.py` e o esquema `atividades`, que não são necessários ao funcionamento; ficam no repositório de documentos do programa.
- Documentação: arquitetura e configuração do GitHub reescritas (Pages próprio, proteção da `main` e das tags do motor, domínio próprio, transferência para a prefeitura).

**Migração de um município** (num PR próprio, `[CONFIG] Motor v0.5.0`):

1. `python ../atlas-motor/scripts/atualizar_motor.py --versao v0.5.0`.
2. No `[publicacao]` do `atlas.toml`, apague `ativa`, `url_base` e `repositorio` e acrescente:
   `hospedagem = "pages"` (ou `"artefato"`, se o repositório for privado), `url = "https://youthmappers-ufv.github.io/atlas-<cidade>/"` (vazio com `"artefato"`) e `dominio = ""`.
3. No `.github/workflows/publicar.yml`, apague a linha `secrets: inherit`.
4. Se o repositório tiver `docs/decisoes.md` ou `dados/curados/atividades.csv`, mova-os para o repositório de documentos do programa.
5. Copie do modelo do motor os textos de repositório público (`README.md`, `CONTRIBUTING.md`, `LICENCAS.md`, modelos de issue e PR), ajustando o nome do município.
6. `python ../atlas-motor/scripts/validar.py` (0 erros) e `python ../atlas-motor/scripts/instalar_ganchos.py`.

## v0.4.0 — 2026-10-21

Compatível com v0.3.1: `atualizar_motor.py --versao v0.4.0`.

- `construir.py --previa`: monta o livro e abre o `quarto preview`; enquanto ele estiver aberto, os textos salvos em `atlas/` são copiados para o livro e o navegador recarrega (opções `--porta` e `--sem-navegador`).
- O livro em `_construcao/livro` é atualizado no lugar, preservando `.quarto`, `_site` e `_freeze`: rodar `construir.py` de novo com a prévia aberta (depois de mudar dados ou temas) não falha mais por arquivo em uso.

## v0.3.1 — 2026-10-21

Correção: `atualizar_motor.py --versao v0.3.1`.

- `construir.py` apaga a pasta `_construcao` mesmo quando o Quarto ou o OneDrive deixam itens somente leitura (Windows); antes, a segunda construção local falhava com "Acesso negado". Não afeta o CI.

## v0.3.0 — 2026-10-21

Compatível com v0.2.1: `atualizar_motor.py --versao v0.3.0`. Sem `publicacao.ativa` no `atlas.toml`, nada muda (vale `true`).

- `publicacao.ativa` no `atlas.toml`: com `false`, o workflow de publicação gera site e PDF só como artefato (e o release privado, em tags) e não envia nada ao site público; o segredo `ATLAS_CHAVE_PUBLICACAO` passa a ser opcional. Para municípios sem parceria, como o canário (decisão 0005).
- O validador exige `true` ou `false` (sem aspas); um teste confere que todo passo que publica no site depende da opção.

## v0.2.1 — 2026-10-21

Correção, a partir do teste com um segundo município (São Gotardo). Compatível: `atualizar_motor.py --versao v0.2.1`; nos municípios já criados, trocar à mão o horário dos agendamentos (ver abaixo).

- `novo_local.py` dá a cada município hora (8h a 11h UTC) e minuto próprios nos agendamentos de `atualizar-dados.yml` e `publicar.yml`, tirados do slug; antes, todos baixavam do Overpass e publicavam no mesmo minuto. Rio Paranaíba: `25 8`; São Gotardo: `7 11`.
- `publicar.yml`: segunda tentativa, depois de uma espera aleatória, se o push no `gh-pages` for recusado porque outro município publicou ao mesmo tempo (a `concurrency` não vale entre repositórios).
- `baixar_osm.py`: User-Agent `atlas-motor`, não mais o nome do município-piloto.

## v0.2.0 — 2026-10-21

Compatível com v0.1.0: basta `atualizar_motor.py --versao v0.2.0`.

- Registro para pesquisa e publicações (`pesquisa/`): decisões de arquitetura, diário, ideias de publicação, municípios atendidos e métricas do motor por versão.
- `scripts/serie_historica.py`: série histórica dos indicadores de um município, refeita a partir dos retratos versionados no Git.
- `scripts/metricas_motor.py`: métricas do software, registradas a cada versão (o teste cobra).
- Esquema `atividades` no catálogo (mapatonas, oficinas, campo, reuniões com parceiros; só números agregados) e `atividades.csv` no modelo municipal. Municípios existentes podem criar o arquivo com o cabeçalho do esquema.
- `ler_temas` aceita o formato antigo do `temas.toml` (lista `[[tema]]`), para a série histórica atravessar a migração para o motor.
- `CITATION.cff` para citar o software.

## v0.1.0 — 2026-10-21

Primeira versão, separada do repositório de Rio Paranaíba.

- Catálogo de 9 pranchas (`catalogo/temas.toml`), consultas Overpass e esquemas de dados levantados em campo e de eventos culturais.
- Scripts: `baixar_osm.py` (retrato do OSM), `validar.py` (integridade), `indicadores.py` (completude C_t e Q_t, indicadores internos), `mapas.py`, `construir.py` (monta o livro e renderiza site e PDF).
- Manutenção: `novo_local.py` (repositório de município novo pelo código IBGE), `ativar_tema.py`, `atualizar_motor.py`.
- Modelo do livro Quarto (`livro/`) e modelo de repositório municipal (`modelo-local/`).
- Workflows reutilizáveis: verificar, atualizar dados (PR mensal) e publicar (site e PDF em `youthmappers-ufv/atlas/<slug>/`).
