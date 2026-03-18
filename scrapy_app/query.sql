SELECT DISTINCT category3_code, url, id

	    FROM qoo10_categories

	    WHERE year_date = (

	        SELECT year_date

	        FROM qoo10_categories

	        ORDER BY year_date DESC

	        LIMIT 1

	    )

	

	WITH target AS (

	    SELECT DISTINCT category3_code, url

	    FROM qoo10_categories

	    WHERE year_date = (

	        SELECT year_date

	        FROM qoo10_categories

	        ORDER BY year_date DESC

	        LIMIT 1

	    )

		AND MOD(id, 3) = 2

	),

	collected AS (

	    SELECT DISTINCT category3_code

	    FROM qoo10_plp

	)

	SELECT count(t.url)

	FROM target t

	LEFT JOIN collected c

	       ON t.category3_code = c.category3_code

	WHERE c.category3_code IS NULL;

	

	

	

	

	-- SELECT distinct url FROM qoo10_categories WHERE year_date = ( SELECT year_date FROM qoo10_categories ORDER BY year_date DESC LIMIT 1 );

	

	-- SELECT count(url) FROM qoo10_categories WHERE year_date = ( SELECT MAX(year_date) FROM qoo10_categories ) AND MOD(id, 3) = 2;

	

	-- SELECT count(distinct seller) FROM qoo10_plp WHERE year_date = ( SELECT MAX(year_date) FROM qoo10_plp );

	