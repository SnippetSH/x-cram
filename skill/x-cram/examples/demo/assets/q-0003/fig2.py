"""RC 충전 곡선. 문제의 params에서 값을 읽는다."""
import numpy as np
from xcram_fig import params, pt, pyplot, save

V, tau = params["V"], params["R_ohm"] * params["C_F"]
t_mark = params["t_s"]

plt = pyplot()
fig, ax = plt.subplots(figsize=pt(200, 125))
t = np.linspace(0, 5 * tau, 300)
ax.plot(t * 1e3, V * (1 - np.exp(-t / tau)))
v_mark = V * (1 - np.exp(-t_mark / tau))
ax.plot([t_mark * 1e3], [v_mark], "o", color="black", markersize=3.5)
ax.plot([t_mark * 1e3, t_mark * 1e3, 0], [0, v_mark, v_mark], linestyle=":", color="0.4", linewidth=0.7)
ax.annotate(f"{v_mark:.2f} V", (t_mark * 1e3, v_mark), (t_mark * 1e3 + 1.2, v_mark - 2.2),
            arrowprops=dict(arrowstyle="-", lw=0.5))
ax.axhline(V, linestyle="--", color="0.5", linewidth=0.6)
ax.set_xlabel("시간 (ms)")
ax.set_ylabel("축전기 전압 (V)")
ax.set_xlim(0, 5 * tau * 1e3)
ax.set_ylim(0, V * 1.1)
save(fig)
