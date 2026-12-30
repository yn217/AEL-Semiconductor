# ローカル PDF OCR の試用

Tesseract と使用する言語データをローカルにインストールした環境で、
指定ページの OCR 候補を確認できます。

```sh
python -m sael.core.pdf_ocr document.pdf --page 3 --language eng
```

日本語の言語データがある場合は `--language jpn+eng` を指定できます。
出力は JSON です。原 PDF の SHA-256、ページ番号、単語、信頼度、
描画ページ左上を原点とする正規化矩形を含みます。
OCR は明示実行時のみローカルで動作し、原本や登録済み仕様を変更しません。
候補は要レビューです。文字アンカーや承認済み証跡には自動登録されません。
PDF は 64 MiB まで、OCR 処理は 30 秒までです。

Workbench の原 PDF 表示では言語を選び「OCR候補」を押すと、現在の
ページの候補と矩形を表示します。Tesseract または言語データがない場合は
実行できません。ローカル表示用の読み取り経路は
`/api/document-ocr/{snapshot}/{artifact}/{page}?language=eng` です。
登録済み原本のハッシュを照合し、結果は保存しません。
