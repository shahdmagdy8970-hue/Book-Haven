-- Lab 5 - Part II - Problem 2: the SQL of the new website pages (database: library)
-- Run:  mysql -u root -p library < problem2_Queries.sql
-- INTERSECT and EXCEPT (F2.6) need MySQL 8.0.31 or later.
-- F2.1 and F2.3 use the view book_details (created in problem2_DDL.sql).
USE library;

-- F2.1 Above the average (scalar subquery): books dearer than the average price, most expensive first
SELECT bd.title, bd.author_name AS author, bd.price,
       (SELECT ROUND(AVG(price), 2) FROM book) AS average_price
FROM book_details bd
WHERE bd.price > (SELECT AVG(price) FROM book)
ORDER BY bd.price DESC;

-- F2.2 (a) Never borrowed (NOT EXISTS): books that were never borrowed
SELECT b.book_id, b.title
FROM book b
WHERE NOT EXISTS (SELECT * FROM loan l WHERE l.book_id = b.book_id)
ORDER BY b.book_id;

-- F2.2 (b) Never borrowed (NOT EXISTS): members who never borrowed a book
SELECT m.member_id, m.name, m.email
FROM member m
WHERE NOT EXISTS (SELECT * FROM loan l WHERE l.member_id = m.member_id)
ORDER BY m.member_id;

-- F2.3 (a) Best of the category (correlated subquery): the most expensive book of each category
SELECT bd.category_name, bd.title, bd.price
FROM book_details bd
WHERE bd.price = (SELECT MAX(x.price) FROM book x WHERE x.category_id = bd.category_id)
ORDER BY bd.category_name;

-- F2.3 (b) Best of the category (correlated subquery): books dearer than the average of their own category
SELECT bd.category_name, bd.title, bd.price,
       (SELECT ROUND(AVG(x.price), 2) FROM book x WHERE x.category_id = bd.category_id) AS category_average
FROM book_details bd
WHERE bd.price > (SELECT AVG(x.price) FROM book x WHERE x.category_id = bd.category_id)
ORDER BY bd.category_name, bd.price DESC;

-- F2.4 (a) Active members (derived table): the average number of loans per member (0 loans count too)
SELECT ROUND(AVG(t.loans), 2) AS average_loans
FROM (SELECT m.member_id, COUNT(l.loan_id) AS loans
      FROM member m
      LEFT JOIN loan l ON l.member_id = m.member_id
      GROUP BY m.member_id) t;

-- F2.4 (a) Active members (derived tables): members who have more loans than this average
SELECT m.member_id, m.name, t.loans, ROUND(av.average_loans, 2) AS average_loans
FROM (SELECT m1.member_id, COUNT(l.loan_id) AS loans
      FROM member m1
      LEFT JOIN loan l ON l.member_id = m1.member_id
      GROUP BY m1.member_id) t
JOIN member m ON m.member_id = t.member_id
JOIN (SELECT AVG(c.loans) AS average_loans
      FROM (SELECT COUNT(l.loan_id) AS loans
            FROM member m2
            LEFT JOIN loan l ON l.member_id = m2.member_id
            GROUP BY m2.member_id) c) av
WHERE t.loans > av.average_loans
ORDER BY t.loans DESC, m.name;

-- F2.4 (b) Active members (EXISTS): authors who have at least one book that was borrowed
SELECT a.author_id, a.name AS author
FROM author a
WHERE EXISTS (SELECT * FROM book b
              JOIN loan l ON l.book_id = b.book_id
              WHERE b.author_id = a.author_id)
ORDER BY a.name;

-- F2.5 (a) Reviews (LEFT JOIN, CASE, COALESCE): every book with its reviews, average rating and a label
SELECT b.book_id, b.title,
       COUNT(r.review_id) AS reviews,
       COALESCE(ROUND(AVG(r.rating), 2), 0) AS average_rating,
       CASE WHEN COUNT(r.review_id) = 0 THEN 'No review'
            WHEN AVG(r.rating) >= 4.5   THEN 'Excellent'
            WHEN AVG(r.rating) >= 3.5   THEN 'Good'
            ELSE 'Fair' END AS label
FROM book b
LEFT JOIN review r ON r.book_id = b.book_id
GROUP BY b.book_id, b.title
ORDER BY average_rating DESC, b.title;

-- F2.5 (b) Reviews (HAVING): books whose average rating is higher than the average of all the ratings
SELECT b.book_id, b.title,
       COUNT(r.review_id) AS reviews,
       ROUND(AVG(r.rating), 2) AS average_rating,
       (SELECT ROUND(AVG(rating), 2) FROM review) AS all_ratings_average
FROM book b
JOIN review r ON r.book_id = b.book_id
GROUP BY b.book_id, b.title
HAVING AVG(r.rating) > (SELECT AVG(rating) FROM review)
ORDER BY average_rating DESC, b.title;

-- F2.6 (a) Countries and people (UNION): countries of the authors and of the publishers, each once
SELECT country FROM author    WHERE country IS NOT NULL
UNION
SELECT country FROM publisher WHERE country IS NOT NULL
ORDER BY country;

-- F2.6 (b) Countries and people (INTERSECT): countries that have both an author and a publisher
SELECT country FROM author    WHERE country IS NOT NULL
INTERSECT
SELECT country FROM publisher WHERE country IS NOT NULL
ORDER BY country;

-- F2.6 (c) Countries and people (EXCEPT): countries that have an author but no publisher
SELECT country FROM author    WHERE country IS NOT NULL
EXCEPT
SELECT country FROM publisher WHERE country IS NOT NULL
ORDER BY country;

-- F2.6 (d) Countries and people (UNION): authors and members in one list, sorted by name
SELECT name, 'Author' AS type FROM author
UNION
SELECT name, 'Member' AS type FROM member
ORDER BY name;
