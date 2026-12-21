Introduction to Database Systems – Alexandria National University, Fall 2026

- Student: Shahd Magdy Abdelghany – ID: 2304047

## Repository content

```
library_system/
  problem2_DDL.sql       # LIBRARY database, seven tables (new: review) + view book_details (bonus)
  problem2_DML.sql       # seed data (6 authors, 3 publishers, 3 categories, 10 books, 5 members, 12 loans, 9 reviews)
  problem2_Queries.sql   # the SQL of the Lab 5 pages F2.1 - F2.6
  website/               # Flask website (Lab 2 + Lab 3 + Lab 4 pages + the new Lab 5 pages)
  README.md
```

## Requirements

- MySQL Server **8.0.31 or later** (`INTERSECT` and `EXCEPT` need it; the `mysql` client must work from the terminal). Check with `mysql -u root -p -e "SELECT VERSION();"`
- Python 3.10 or newer

## 1. The LIBRARY database

```
mysql -u root -p < problem2_DDL.sql
mysql -u root -p < problem2_DML.sql
mysql -u root -p < website/library_extra_tables.sql
mysql -u root -p library < problem2_Queries.sql
```

Tables: `author`, `publisher`, `category`, `book`, `member`, `loan`, `review` (new in Lab 5), and the view `book_details` (bonus: the join of book, author, publisher and category).
Deleting an author deletes all of the author's books, and deleting a book deletes its loans and its reviews (`ON DELETE CASCADE`). A review has a `rating` from 1 to 5 (`CHECK`) and a member can review a book only once (`UNIQUE (book_id, member_id)`).
`loan.return_date` is `NULL` while the book is still borrowed.

> **Windows PowerShell:** the `<` sign does not work there. Open `mysql -u root -p` from the repository folder and type `source problem2_DDL.sql`, then `source problem2_DML.sql`, `source website/library_extra_tables.sql` and `source website/lab2_schema.sql`.

> Re-running `problem2_DDL.sql` deletes the `library` database, so run `website/library_extra_tables.sql`
> (favorites and featured book) again after it.

`problem2_Queries.sql` contains the SQL of every new Lab 5 page, each one after a comment `-- F2.1`, `-- F2.2`, ... `-- F2.6`. F2.1 and F2.3 use the view `book_details`.

## 2. Run the website

The website also needs the Lab 2 database (`registration`: the users). Run these once, **after** step 1:

```
mysql -u root -p < website/lab2_schema.sql
mysql -u root -p < website/library_extra_tables.sql
```

Then, from the repository folder:

```
cd website

# create and activate a virtual environment
python -m venv venv
venv\Scripts\activate            # Windows
# source venv/bin/activate       # Linux / macOS

pip install -r requirements.txt

# create the settings file
copy .env.example .env           # Windows
# cp .env.example .env           # Linux / macOS
```

Open `.env` and fill it in:

```
DB_HOST=localhost
DB_USER=root
DB_PASS=<your MySQL password>
DB_NAME_USERS=registration
DB_NAME_LIBRARY=library
SECRET_KEY=<any long random text>
ADMIN_EMAILS=<the email you will register with>
```

Start the server:

```
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in the browser.

## 4. Using the website

1. Click **Register** and create an account. To get administrator rights, register with the same email you wrote in
   `ADMIN_EMAILS` (typed in English letters, exactly the same). Several admins can be separated by commas.
2. After login you land on the **Library** page (Lab 3): list, search, favorites, featured book, and for admins
   add / edit / delete of books and authors. A book now also has a **publisher**, a **category** and a **publish year**.
3. The Lab 4 pages are in the **Library numbers** menu and the **Catalogue** tab (administrators only):

| Menu button | URL | Page | SQL features |
|---|---|---|---|
| Search | `/search` | **F2.1** title keyword, minimum and maximum price, category; cheapest first | `WHERE`, `LIKE`, `BETWEEN`, `ORDER BY` |
| Catalogue | `/catalogue` | **F2.2** all books with author, publisher and category names | `JOIN` |
| Reports | `/reports` | **F2.3** books and average price per category; authors with at least 2 books; total, smallest and largest price | `GROUP BY`, `HAVING`, aggregates |
| Loans | `/loans` | **F2.4** loans not returned yet; members who never borrowed; books never borrowed | `JOIN`, `LEFT JOIN` |
| Most borrowed | `/most-borrowed` | **F2.5** the 3 most borrowed books and the member with the most loans | `GROUP BY`, `ORDER BY`, `LIMIT` |
| Authors | `/authors-books` | **F2.6** every author with the number of books (0 included); books whose author and publisher are from the same country | `LEFT JOIN`, `JOIN` |

4. The **new Lab 5 pages** are in the **Insights** menu of the top bar (administrators only, see *Roles* below):

| Menu button      | URL                | Page                                                                                                         | SQL features                              |
| ---------------- | ------------------ | ------------------------------------------------------------------------------------------------------------ | ----------------------------------------- |
| Above avg        | `/above-average`   | **F2.1** books dearer than the average price of the library, most expensive first                            | scalar subquery, view `book_details`      |
| Never borrowed   | `/never-borrowed`  | **F2.2** books never borrowed; members who never borrowed                                                    | `NOT EXISTS`                              |
| Best of category | `/best-of-category`| **F2.3** most expensive book of each category; books dearer than the average of their own category          | correlated subquery, view `book_details`  |
| Active members   | `/active-members`  | **F2.4** average loans per member and members above it; authors with at least one borrowed book              | derived table, `EXISTS`                   |
| Reviews          | `/reviews`         | **F2.5** every book with number of reviews, average rating and label; books above the average of all ratings | `LEFT JOIN`, `CASE`, `COALESCE`, `HAVING` |
| Countries        | `/countries-people`| **F2.6** countries of authors and publishers; with both; with an author but no publisher; authors + members | `UNION`, `INTERSECT`, `EXCEPT`            |

5. **Rate a book (Lab 5):** open a book from the **Library** page (click its cover or title) and use the **Reviews** box at the bottom: choose 1-5 and press *Submit*. Your login email is matched with `member.email`; if no member has this email, one is created automatically. A second rating of the same book replaces the first one (`UNIQUE (book_id, member_id)`), and *Remove my review* deletes it. The new rating appears at once on the **Reviews** page.
6. **Bonus (prepared statements):** the Search page (Lab 4 F2.1) uses placeholders (`%s`), so the text typed by the user is
   sent to MySQL as data and is never pasted into the SQL text.
7. Administrators also have an **Admin** button (`/admin`).

## Notes

- Only a user whose email is in `ADMIN_EMAILS` can add, edit or delete library data (checked in the Flask backend).
- The seed images used by `problem2_DML.sql` are in `website/static/images/`.
- Do not upload `.env` or `venv/` to GitHub (they are listed in `.gitignore`).

## Troubleshooting

| Problem | Fix |
|---|---|
| `Access denied for user 'root'` | `DB_PASS` in `.env` is wrong |
| `Unknown database 'library'` / `'registration'` | run the SQL scripts of steps 2 and 3 |
| `Table 'library.favorites' doesn't exist` | run `website/library_extra_tables.sql` |
| `403 - You do not have permission` | your login email is not exactly the one in `ADMIN_EMAILS`; fix `.env`, restart the server, log out and log in again |

## Roles

| Page | Member | Administrator |
| ---- | :----: | :-----------: |
| Books (browse, filter, open a book, rate it) | yes | yes |
| Favorites | yes | yes |
| Search | yes | yes |
| **Admin** (add, edit and delete books and authors, choose the featured book, **mark a book as lent or returned**, library totals) | 403 | yes |
| Catalogue, Library numbers (Reports, Loans, Most borrowed, Authors), Insights (Lab 5 pages F2.1-F2.6) | 403 | yes |

A member who types the address of an administrator page gets a "403 - administrators only" page, and the server refuses the
add / edit / delete requests too. **To see every page in the discussion, log in with the email written in `ADMIN_EMAILS`
(`website/.env`).**

## Browsing the books

The **Books** page has a filter bar: title, author, **category**, price range and **Sort by** (library order, title, price, best rated, newest).
Every book shows whether it is **Available** or **On loan** (a loan whose `return_date` is `NULL` means the book is still out; in the seed data book 9 is on loan).

The administrator controls the availability of a book in **Admin**: *Lend* (choose the member) creates a loan with no `return_date`, so the book shows **On loan**;
*Mark returned* sets the `return_date`, so the book is **Available** again.
