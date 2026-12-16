// The subkind picker's search (app/OutfitBuddy/OBCore.c, F59): ob_subkind_matches and ob_subkind_search.
// Built and run by tests/test_type_search.py; prints "ok" and exits 0, or names each failure and exits 1.
#include <stdio.h>
#include <string.h>
#include "OBCore.h"

static int failures;

static void check(int ok, const char *what) {
	if (ok) return;
	failures++;
	printf("FAIL %s\n", what);
}

int main(void) {
	// The shirt list as GET /kinds sends it (a part of it), in its order.
	const char *shirts[] = {"t-shirt", "long-sleeve-tee", "v-neck", "polo", "quarter-zip", "henley", "other"};
	const size_t n = sizeof shirts / sizeof shirts[0];
	size_t out[16];

	check(ob_subkind_matches("quarter-zip", "zip"), "'zip' finds quarter-zip");
	check(ob_subkind_matches("long-sleeve-tee", "long sleeve"), "'long sleeve' finds long-sleeve-tee");
	check(ob_subkind_matches("long-sleeve-tee", "long-sleeve"), "'long-sleeve' finds long-sleeve-tee");
	check(ob_subkind_matches("long-sleeve-tee", "longsleeve"), "'longsleeve' finds long-sleeve-tee");
	check(ob_subkind_matches("long-sleeve-tee", "Long Sleeve"), "case is ignored");
	check(ob_subkind_matches("long-sleeve-tee", "  tee  long "), "words in any order, extra spaces");
	check(ob_subkind_matches("t-shirt", "tshirt"), "'tshirt' finds t-shirt");
	check(ob_subkind_matches("v-neck", "v neck"), "'v neck' finds v-neck");
	check(!ob_subkind_matches("polo", "zip"), "'zip' does not find polo");
	check(!ob_subkind_matches("long-sleeve-tee", "long zip"), "every word must be there");
	check(!ob_subkind_matches("long-sleeve-tee", "sleevelong"), "a word's letters stay in their order");
	check(ob_subkind_matches("polo", ""), "'' matches");
	check(ob_subkind_matches("polo", " - "), "only marks matches like ''");
	check(ob_subkind_matches("polo", NULL), "NULL query matches");
	check(!ob_subkind_matches(NULL, "polo"), "NULL subkind matches nothing");

	size_t found = ob_subkind_search(shirts, n, "", out);
	check(found == n, "'' lists all");
	for (size_t i = 0; i < found; i++) check(out[i] == i, "'' keeps the list's order");
	found = ob_subkind_search(shirts, n, "zip", out);
	check(found == 1 && out[0] == 4, "'zip' finds only quarter-zip");
	found = ob_subkind_search(shirts, n, "long sleeve", out);
	check(found == 1 && out[0] == 1, "'long sleeve' finds only long-sleeve-tee");
	found = ob_subkind_search(shirts, n, "e", out);
	check(found == 5 && out[0] == 1 && out[1] == 2 && out[4] == 6,"'e' finds all with an e, in order");
	found = ob_subkind_search(shirts, n, "nothing-like-it", out);
	check(found == 0, "no match lists none");

	if (failures) return 1;
	printf("ok subkind search\n");
	return 0;
}
