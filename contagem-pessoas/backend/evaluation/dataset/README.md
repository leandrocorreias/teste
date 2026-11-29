# Dataset de precisão

Coloque aqui fotos reais de praças de alimentação e um `reference.csv`:

```
arquivo;contagem_manual;observacao
praca_01.jpg;87;sábado 13h, setor A
praca_02.jpg;143;sábado 13h, setor B
```

* Conte manualmente olhando a foto em resolução original (com zoom), de forma
  independente do sistema — de preferência duas pessoas, usando a média.
* Use fotos variadas: lotação baixa/alta, iluminação diferente, ângulos, distância.
* Rode: `python -m evaluation.evaluate --dataset evaluation/dataset --annotate saida/`
* Compare: `--model head`, `--preset balanced`, `--confidence 0.2`.

As fotos deste diretório não são versionadas (veja `.gitignore`).
