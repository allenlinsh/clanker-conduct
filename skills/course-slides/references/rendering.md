# Render a course PDF

Keep the JSON and PDF together. Set `SLIDES_SKILL` to the installed skill directory and run this from the folder containing the JSON.

```sh
uv run "$SLIDES_SKILL/scripts/render.py" median.json median.pdf --label "Lecture"
```

The script declares its ReportLab dependency for uv. A Python environment with ReportLab 4.4.9 can also run it directly. It replaces the PDF only after every page fits.

## Source format

The deck title supplies the cover automatically. Put an optional framing question in `subtitle`. This source makes a cover and one teaching slide.

```json
{
  "title": "The median",
  "subtitle": "Which reading falls in the middle after you sort three measurements?",
  "slides": [
    {
      "title": "The middle reading is 5",
      "body": "A sensor reports 9, 3 and 5. Sort the three readings from smallest to largest. The middle value is called the median.",
      "code": [
        "readings = [9, 3, 5]",
        "ordered = sorted(readings)   # [3, 5, 9]",
        "print(ordered[1])            # 5"
      ],
      "takeaway": "One reading is below 5 and one is above it."
    }
  ]
}
```

When the next group of slides introduces a different topic, insert a divider before its first teaching slide. This entry in `slides` introduces even-sized groups after the learner has found the median of three readings.

```json
{"section": "An even number of readings", "subtitle": "What if two readings share the middle?"}
```

The cover opens section 1. Later dividers are numbered from 2. Put dividers between teaching slides. Each gets a pale blue background, a small blue label, a large dark title and an optional subtitle. The top rule and page counter match the teaching slides. On the cover, the lecture label and title appear just once. The full breadcrumb returns on later pages.

Give each teaching slide a `title`. Add `body` for explanation and `takeaway` for a consequence or a prediction the learner is ready to make. Choose one exhibit when an example needs it.

| Field | Input |
| --- | --- |
| `table` | Rows of strings with the same number of cells. The first row supplies the headers. |
| `code` | Lines of printable ASCII. Use spaces for indentation and an empty string for a blank line. |
| `figure` | A diagram from the bundled [figure registry](../scripts/figures.py). Available names are `shared-prefix`, `worker-time` and `completion-tree`. |
| `image` | A local PNG or JPEG, for example `"image": "figures/queue.png"`. Use a path relative to the JSON. The renderer centers the image and preserves its proportions. Keep the image with the source when sharing it. |

The canvas is 960 × 540 points. Check the exported PDF for line breaks, code indentation, table headers and space above the footer.
