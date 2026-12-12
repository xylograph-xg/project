/* Uniformised three-state backward recursion. Rows of the jump arrays are sources. */
#include <math.h>
#include <stddef.h>

void interval_steps(double *values, size_t steps, const double *low, const double *high,
                    const double *radiative, const double *nonrad, double lambda,
                    int maximize, int gate_open) {
    for (size_t n = 0; n < steps; n++) {
        const double *v = values + 3*n;
        double *next = values + 3*(n+1);
        for (int s = 0; s < 3; s++) {
            double exit = radiative[s] + nonrad[s];
            double fate = radiative[s] * gate_open;
            for (int d = 0; d < 3; d++) {
                if (s == d) continue;
                double rate = ((v[d] >= v[s]) == maximize) ? high[3*s+d] : low[3*s+d];
                exit += rate;
                fate += rate * v[d];
            }
            next[s] = (1.0 - exit/lambda)*v[s] + fate/lambda;
        }
    }
}
