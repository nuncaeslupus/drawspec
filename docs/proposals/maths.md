# Eight kinds for a mathematics course

Built. The owner sent a poster, "12 mathematical ideas behind modern technology" (seen as
screenshots), and asked for what drawspec could not draw yet, useful to reelspec too.

## What the twelve ideas needed

| Idea | Drawn by |
|---|---|
| Fourier analysis, wavelets | `waves` |
| Bayes' theorem | `distribution` |
| Graph theory, Markov chains | `vertices` |
| Numerical optimisation | `contour` |
| Error-correcting codes | `array` |
| Singular value decomposition | `transform` |
| Finite elements | `mesh` |
| Stochastic processes | `walk` |
| Information theory | `timing` (the bit signal) — already there |
| Game theory | `matrix` with a `scale` — already there |

The kinds are general, not the poster's panels: `array` is as much a binary search as a
flipped bit, `vertices` as much a road map as a weather model.

## Originals

The poster was looked at. The rest were found by search and **not opened**; they say that
the figure is a common one, not how each draws it.

- `waves`: [a square wave from its harmonics](https://www.wikipedia.org/wiki/File:SquareWaveFourierArrows.gif), [wavelets](https://en.wikipedia.org/wiki/Wavelet).
- `distribution`: [Bayesian inference, Oxford](https://www.maths.ox.ac.uk/node/15543).
- `vertices`: [graphs and Markov chains, Illinois CS 357](https://courses.grainger.illinois.edu/cs357/fa2022/notes/ref-13-markov.html), [Dijkstra, Cornell CS 2112](https://www.cs.cornell.edu/courses/cs2112/2021fa/lectures/ssp/).
- `contour`: [optimisation notes, Toronto CSC 321](https://www.cs.toronto.edu/~lczhang/321/notes/notes08.pdf), [descent and momentum](https://arxiv.org/pdf/2205.00832).
- `array`: [binary search animation, Pearson](https://liveexample.pearsoncmg.com/dsanimation/BinarySearcheBook.html), [binary search](https://en.wikipedia.org/wiki/Binary_search).
- `mesh`: [plate with a circular hole, MathWorks](https://www.mathworks.com/help/pde/ug/stress-concentration-in-plate-with-circular-hole.html), [stress concentrations, MIT 2.002](https://ocw.mit.edu/courses/2-002-mechanics-and-materials-ii-spring-2004/).
- `transform`, `walk`: only the poster.

## What every one of them promises

The picture is computed, so it cannot contradict its words: a sum is the sum of its
parts, a density has area 1, the heavy route is the lightest, a chain's probabilities add
up to 1, descents take the steps their rate gives, the three steps of a decomposition
multiply back into the matrix, and a walk's seed always draws the same paths.

`mesh` is the exception: it illustrates a result the author knows and solves nothing.

## What is refused

Measured data (a `chart`), formulas (surfaces and densities are named), placed nodes, and
numbers on the axes of made-up paths. Each refusal says what to use instead.

## For reelspec

Every drawing comes in named pieces in the order a teacher would draw them: each wave,
each step of a descent, each row and its marks, each edge as `from->to`, or its own `id`
when it has one. A wave, a row or a path is named by its `id`, so give one to what you
want to pick out by name.

## Not done

Typeset formulas (the integral or the fraction above each picture of the poster). They
would serve every kind, need a mathematics font, and are a feature of their own.
