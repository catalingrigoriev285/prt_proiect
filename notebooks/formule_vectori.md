# Formulele folosite pentru vectorii din baza de date

Fiecare fragment de CV (rezumat, loc de muncă, studii, competențe...) este transformat de modelul `bge-m3`
într-un vector cu $n = 1024$ componente:

$$
\mathbf{a} = (a_1, a_2, \dots, a_n)
$$

Exemplele de mai jos folosesc vectori cu 2 componente, ca să poată fi calculate de mână.
Formulele sunt aceleași pentru 1024 de componente.

---

## 1. Produsul scalar

$$
\mathbf{a} \cdot \mathbf{b} = \sum_{i=1}^{n} a_i \, b_i = a_1 b_1 + a_2 b_2 + \dots + a_n b_n
$$

Este mare când ambii vectori au valori mari pe aceleași dimensiuni.

## 2. Lungimea (norma) unui vector

$$
\lVert \mathbf{a} \rVert = \sqrt{\mathbf{a} \cdot \mathbf{a}} = \sqrt{\sum_{i=1}^{n} a_i^2}
$$

Exemplu: $\lVert (4.8,\ 0.40) \rVert = \sqrt{4.8^2 + 0.40^2} = \sqrt{23.04 + 0.16} = \sqrt{23.2} \approx 4.817$

## 3. Asemănarea cosinus

$$
\cos(\mathbf{a}, \mathbf{b}) = \frac{\mathbf{a} \cdot \mathbf{b}}{\lVert \mathbf{a} \rVert \, \lVert \mathbf{b} \rVert} = \cos\theta
$$

unde $\theta$ este unghiul dintre cei doi vectori. Rezultatul este între $-1$ și $1$:

| unghi $\theta$ | $\cos\theta$ | ce înseamnă pentru două texte |
|---|---|---|
| 0° | 1 | același sens |
| 30° | 0.87 | foarte apropiate |
| 60° | 0.50 | parțial legate |
| 90° | 0 | fără legătură |
| 180° | −1 | sens opus |

**Lungimea nu contează, doar direcția:** pentru orice $k > 0$,

$$
\cos(k\,\mathbf{a}, \mathbf{b}) = \cos(\mathbf{a}, \mathbf{b})
$$

### Exemplu de calcul

Întrebarea are vectorul $\mathbf{a} = (4.8,\ 0.40)$, iar $\lVert \mathbf{a} \rVert \approx 4.817$.

**Fragmentul $\mathbf{b} = (3.0,\ 2.0)$:**

$$
\mathbf{a} \cdot \mathbf{b} = 4.8 \cdot 3.0 + 0.40 \cdot 2.0 = 15.2
\qquad
\lVert \mathbf{b} \rVert = \sqrt{13} \approx 3.606
$$

$$
\cos(\mathbf{a}, \mathbf{b}) = \frac{15.2}{4.817 \cdot 3.606} = \frac{15.2}{17.37} \approx 0.88
$$

**Fragmentul $\mathbf{c} = (0.40,\ 4.8)$** (aceleași numere, inversate):

$$
\cos(\mathbf{a}, \mathbf{c}) = \frac{4.8 \cdot 0.40 + 0.40 \cdot 4.8}{4.817 \cdot 4.817} = \frac{3.84}{23.2} \approx 0.17
$$

**Fragmentul $\mathbf{d} = (0.48,\ 0.04) = \tfrac{1}{10}\,\mathbf{a}$** (aceeași direcție, de 10 ori mai scurt):

$$
\cos(\mathbf{a}, \mathbf{d}) = \frac{2.32}{4.817 \cdot 0.4817} = \frac{2.32}{2.32} = 1
$$

## 4. Distanța cosinus (operatorul `<=>` din pgvector)

pgvector întoarce o distanță: cu cât e mai mică, cu atât fragmentele sunt mai apropiate.

$$
d(\mathbf{a}, \mathbf{b}) = 1 - \cos(\mathbf{a}, \mathbf{b})
\qquad d \in [0,\ 2]
$$

Interogarea `NEAREST` din `cvparser/store.py` ordonează fragmentele după $d$, crescător (indexul HNSW cu
`vector_cosine_ops` le găsește repede).

## 5. Scorul afișat în aplicație

`store.search` transformă distanța înapoi în asemănare:

$$
\text{scor} = 1 - d(\mathbf{a}, \mathbf{b}) = \cos(\mathbf{a}, \mathbf{b})
$$

Un CV are mai multe fragmente. Scorul lui este al celui mai apropiat fragment:

$$
\text{scor}(\text{CV}) = \max_{\mathbf{f} \,\in\, \text{fragmentele CV-ului}} \cos(\mathbf{q}, \mathbf{f})
$$

unde $\mathbf{q}$ este vectorul întrebării.

## 6. Normalizarea

Prin împărțirea la lungime, orice vector devine un vector de lungime 1:

$$
\hat{\mathbf{a}} = \frac{\mathbf{a}}{\lVert \mathbf{a} \rVert}
\qquad \lVert \hat{\mathbf{a}} \rVert = 1
$$

Exemplu: $\dfrac{(4.8,\ 0.40)}{4.817} \approx (0.9965,\ 0.0830)$

Pentru vectori normalizați, cosinusul este chiar produsul scalar:

$$
\cos(\mathbf{a}, \mathbf{b}) = \hat{\mathbf{a}} \cdot \hat{\mathbf{b}}
$$

Pe asta se bazează `nearest` din `cvparser/vector_map.py`, care calculează toate scorurile deodată, ca produs
matrice-vector: $\text{scoruri} = V\,\hat{\mathbf{q}}$, unde fiecare rând al matricei $V$ este un fragment normalizat.

## 7. Filtrarea rezultatelor în chat

`search_saved_cvs` din `cvparser/mcp_server.py` folosește notațiile:

- $s_1$ = scorul primului rezultat, $s$ = scorul CV-ului verificat;
- $g = s_1 - s$ = cât de mult rămâne CV-ul în urma primului rezultat;
- $W$ = cuvintele întrebării, $F \subseteq W$ = cuvintele găsite în textul CV-ului;
- `MIN_SCORE` $= 0.50$, `SCORE_MARGIN` $= 0.08$.

Un CV este păstrat dacă este adevărată cel puțin una dintre condiții:

$$
\begin{aligned}
&(1)\quad F = W \text{ (sunt toate cuvintele)} \\
&(2)\quad F \neq \varnothing \ \text{ și } \ g \le 2 \cdot 0.08 = 0.16 \\
&(3)\quad s \ge 0.50 \ \text{ și } \ g \le 0.08
\end{aligned}
$$

Exemplu cu $s_1 = 0.88$:

| scorul $s$ | $g$ | păstrat? |
|---|---|---|
| 0.82 | 0.06 | da, prin (3) |
| 0.75 | 0.13 | doar dacă are măcar un cuvânt al întrebării, prin (2) |
| 0.17 | 0.71 | doar dacă are toate cuvintele, prin (1) |

## 8. Harta vectorilor (PCA)

Funcția `project` din `cvparser/vector_map.py` aduce vectorii de 1024 de dimensiuni pe un plan.

**a) Normalizare și centrare** ($N$ fragmente):

$$
\boldsymbol{\mu} = \frac{1}{N} \sum_{j=1}^{N} \hat{\mathbf{v}}_j
\qquad
X = \begin{pmatrix} \hat{\mathbf{v}}_1 - \boldsymbol{\mu} \\ \vdots \\ \hat{\mathbf{v}}_N - \boldsymbol{\mu} \end{pmatrix}
$$

**b) Descompunerea în valori singulare (SVD):**

$$
X = U \, \Sigma \, V^{T}
\qquad \Sigma = \operatorname{diag}(\sigma_1 \ge \sigma_2 \ge \dots)
$$

Primele două rânduri ale lui $V^{T}$ sunt axele hărții, $\mathbf{e}_1$ și $\mathbf{e}_2$.

**c) Coordonatele unui fragment pe hartă:**

$$
x_j = (\hat{\mathbf{v}}_j - \boldsymbol{\mu}) \cdot \mathbf{e}_1
\qquad
y_j = (\hat{\mathbf{v}}_j - \boldsymbol{\mu}) \cdot \mathbf{e}_2
$$

Întrebarea este pusă pe hartă la fel (`place`), cu $\hat{\mathbf{q}}$ în loc de $\hat{\mathbf{v}}_j$.

**d) Cât din diferențe păstrează harta** (procentul afișat pe pagină):

$$
\text{păstrat} = \frac{\sigma_1^2 + \sigma_2^2}{\sum_k \sigma_k^2}
$$

Harta este doar o aproximare. Săgețile spre cei mai apropiați vecini sunt calculate cu cosinusul din
secțiunea 3, în spațiul complet de 1024 de dimensiuni, nu după distanța de pe hartă.

## 9. Fundalul de densitate al hărții

Funcția `density` din `cvparser/vector_map.py` adună câte o pată gaussiană în jurul fiecărui punct
$(x_j, y_j)$:

$$
D(x, y) = \sum_{j=1}^{N} \exp\!\left( -\frac{(x - x_j)^2 + (y - y_j)^2}{2h^2} \right)
$$

Lățimea petei este

$$
h = 0.8 \cdot \text{spread} \cdot N^{-1/6}
$$

unde $\text{spread}$ este media abaterilor standard ale punctelor pe cele două axe. La final grila este
împărțită la valoarea ei maximă, ca valorile să fie între 0 și 1:

$$
D'(x, y) = \frac{D(x, y)}{\max D}
$$
