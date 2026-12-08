# YouTube community posts → RSS

An unofficial RSS feed of the community posts on https://www.youtube.com/@LilyPichu/posts,
rebuilt once a day by GitHub Actions and served by GitHub Pages.

## Setup (about 10 minutes)

1. **Create a GitHub account** at https://github.com/signup if you don't have one.
2. **Create a repository:** click **+** (top right) → **New repository**. Name it
   something like `lily-posts`, set it to **Public**, and click **Create repository**.
3. **Upload the files:** on the new repo's page, click **uploading an existing file**,
   then drag in the *contents* of this folder: `fetch_posts.py`, `README.md` and the
   `.github` folder. Click **Commit changes**.
   - Check that `.github/workflows/update-feed.yml` shows up in the repo. Hidden folders
     are easy to miss when dragging files. If it's missing, click **Add file → Create new
     file**, type `.github/workflows/update-feed.yml` as the name, paste in the file's
     contents, and commit.
4. **Turn on Pages:** go to **Settings → Pages**. Under **Build and deployment → Source**,
   choose **GitHub Actions**.
5. **Run it once by hand:** go to the **Actions** tab → **Update feed** (left side) →
   **Run workflow** → **Run workflow**. It takes about a minute. A green check means it worked.
6. **Subscribe:** your feed is at

   `https://akrasian0.github.io/lilypichu-posts-rss/feed.xml`

   Paste that into your feed reader. After this, it updates on its own once a day.

## If something goes wrong

- When a run fails, GitHub emails you. Open the failed run in the **Actions** tab and
  click **Build feed** to read the error. The script's messages say whether YouTube
  blocked the request, showed a consent page, or changed its page format.
- One failed run doesn't break the feed. The last good version stays up until a run succeeds.

## Notes

- **Post times are approximate.** YouTube only shows "2 days ago" and similar, so each
  post's date is estimated when the script first sees it. Older posts on the first run
  will be off by up to a day, a week, or more. New posts will be accurate to the day.
- **Edited posts** are updated in the feed, but they keep their original date, so your
  reader won't show them as new.
- `posts.json` is the script's saved post history. Don't delete it, or every post's date
  will be re-estimated.
- To follow a different channel, change `CHANNEL_HANDLE` near the top of `fetch_posts.py`.
- To change the run time, edit the `cron` line in `update-feed.yml`. It's in UTC.
