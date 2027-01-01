# Testov and Zoravin family archive

This is the bilingual bundle behind the public demo. All people, images, records, and
citations are invented. The illustrated portraits, register scans, and PDF are drawn
at build time.

From the repository root, with kinship-site installed, build the demo in a temporary
directory.

```sh
demo_dir=$(mktemp -d)
python examples/demo/make_bundle.py "$demo_dir"
kinship validate --bundle "$demo_dir/bundle" --site "$demo_dir/site.json"
kinship build --bundle "$demo_dir/bundle" --site "$demo_dir/site.json" --out "$demo_dir/dist"
kinship serve "$demo_dir/dist"
```

Explore the [interactive tree](http://127.0.0.1:8000/tree/): six generations with second marriages
and half-siblings. The family area names all 54 people. On the [local
preview](http://127.0.0.1:8000/), compare [Lev Testov’s public
tree](http://127.0.0.1:8000/person/I9/) with [his tree in the family
area](http://127.0.0.1:8000/family/person/I9/).
The public tree shows anonymous living relatives. The family area includes named
relatives, a private document, and printable reports. The local family area opens
without a login.
