"""q-0003 정답을 params에서 다시 계산한다. 마지막 줄에 숫자만 출력한다."""
import math
from xcram_fig import params

tau = params["R_ohm"] * params["C_F"]
print(params["V"] * (1 - math.exp(-params["t_s"] / tau)))
