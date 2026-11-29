# Agnia's research portfolio

Open `index.html` in a browser for a local preview. The page includes a checked-in publication list, so the preview works without a server or a live API request.

## Publish and refresh

Push this project to the public `hugnia.github.io` repository. In **Settings → Pages → Build and deployment**, set **Source** to **GitHub Actions**, then run **Update and publish research portfolio** from the Actions tab to import the latest publications and publish. The scheduled refresh runs once a week on Mondays at 08:24 UTC. You can also run it manually from the Actions tab. Pushes to the default branch publish site edits using the most recent saved publication list.

The workflow imports arXiv preprints and published records from Agnia's OpenAlex author profile. It also checks the public Google Scholar profile when available. It merges the results with the checked-in catalogue and the most recent publication snapshot, then uploads the updated site to GitHub Pages. If arXiv or OpenAlex is temporarily unavailable, the workflow fails and the previous Pages deployment stays live.

**Papers & Studies** opens in **Most cited** order using Google Scholar counts. Papers with fewer than 10 citations are under **More papers**, and search can open that section when it finds a match. Papers with the same count are sorted by year, newest first, then by title. Entries without a Scholar count appear below the toggle. **By year** shows the full list, newest first. When Scholar is unavailable, the workflow uses the last saved counts.

Author lists use publication order and display initials and surnames. The workflow uses published author lists from OpenAlex and preprint author lists from arXiv. A curated author list in the catalogue can take precedence by using `"authors_source": "manual"`.

The **Selected work** carousel uses the six research contributions from the CV. Edit those cards in `index.html` to change which studies are featured.

## Add a write-up or video

Edit the study in `data/publications.json`. The `writeups` and `videos` arrays use entries like `{"label": "Watch on LinkedIn", "url": "https://…"}`. Add a study with its title, year, and DOI or arXiv link if it has yet to appear in this file. The workflow checks the Kairos article sitemap and Agnia's JetBrains author archive. It attaches a write-up automatically when its headline matches the study title. Add write-ups with other headlines to the catalogue directly.

LinkedIn posts are added via their public share links. The site uses no LinkedIn account credentials or personal-post feed.

After editing the catalogue, run `python3 scripts/update_publications.py --offline` to refresh the local preview. Run the same command without `--offline` to check the live sources locally.

## Remove a study or link

For **Papers & Studies**, add a DOI URL, arXiv URL, or full study title to `studies` in `data/publication_exclusions.json` to exclude the entire entry. Prefer a DOI or arXiv URL so the rule still works if the title changes. Add a URL to `links` to hide that link everywhere in the catalogue while keeping the study. Both rules apply to saved and newly imported results.

For a hand-added write-up or video, you can also delete its entry from `data/publications.json`. Add the URL to `links` if you also want to block automatic rediscovery. The **Selected work**, **Research topics**, and **CV** sections are edited separately in their HTML files.
