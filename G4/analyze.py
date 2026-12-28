#!/usr/bin/env python3
"""Compare phase4 EIG and random outputs. Standard library, optional matplotlib plot."""
import argparse
import csv
import json
import math
from pathlib import Path

def entropy(ps):
    return -sum(p * math.log2(p) for p in ps if p > 0)

def read_run(path):
    filename = path / 'observations.csv'
    if not filename.exists():
        raise FileNotFoundError(f'Chưa có {filename}')
    rows = list(csv.DictReader(filename.open(encoding='utf-8')))
    curve = [2.0]
    for r in rows:
        curve.append(entropy(float(r[h]) for h in ('H_L3','H_SPORT','H_DPORT','H_BOTH')))
    summary = json.loads((path / 'summary.json').read_text(encoding='utf-8'))
    return curve, summary

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', default='results-phase4')
    args = ap.parse_args()
    folder = Path(args.input)
    data = {}
    for mode in ('eig', 'random'):
        path = folder / mode
        if path.exists():
            data[mode] = read_run(path)
            curve, summary = data[mode]
            print(f'{mode.upper()}: observed={summary["n_observed"]}/{summary["n_probes"]}; '
                  f'entropy={curve[-1]:.4f} bit; posterior={summary["posterior"]}')
    if not data:
        raise RuntimeError('Không thấy thư mục eig/ hoặc random/ chứa kết quả')
    output = folder / 'comparison.csv'
    longest = max(len(v[0]) for v in data.values())
    with output.open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['probes_sent', 'eig_entropy_bits', 'random_entropy_bits'])
        for idx in range(longest):
            writer.writerow([idx] + [f'{data[m][0][idx]:.6f}' if m in data and idx < len(data[m][0])
                                     else '' for m in ('eig','random')])
    print('Lưu:', output)
    try:
        import matplotlib.pyplot as plt
        for mode,(curve,_) in data.items():
            plt.plot(range(len(curve)), curve, marker='.', label=mode.upper())
        plt.xlabel('Số probe đã gửi')
        plt.ylabel('Entropy hậu nghiệm (bit)')
        plt.title('CTN Giai đoạn 4: Bayesian EIG và random probing')
        plt.legend()
        plt.grid(True)
        plt.tight_layout()
        fig = folder / 'comparison.png'
        plt.savefig(fig, dpi=160)
        print('Lưu:', fig)
    except ImportError:
        print('Chưa có matplotlib: chỉ tạo comparison.csv (vẫn đầy đủ dữ liệu).')

if __name__ == '__main__':
    main()
