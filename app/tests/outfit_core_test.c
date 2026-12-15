// Tests for app/OutfitBuddy/OBOutfitCore.c, built with the host's cc by tests/test_app_outfits.py:
//   cc -std=c99 -Wall -Werror -I app/OutfitBuddy app/OutfitBuddy/OBCore.c app/OutfitBuddy/OBOutfitCore.c
//      app/tests/outfit_core_test.c -o outfit_core_test
//   ./outfit_core_test          runs the tests; prints "ok N checks" or each failure, exits 1 on a failure
//   ./outfit_core_test reasons  prints the Doesn't work reasons, one name per line
#include "OBCore.h"
#include "OBOutfitCore.h"

#include <stdio.h>
#include <string.h>

static int checks, failures;

#define CHECK(cond)                                                              \
	do {                                                                         \
		checks++;                                                                \
		if (!(cond)) {                                                           \
			failures++;                                                          \
			fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);      \
		}                                                                        \
	} while (0)

static void test_vibes(void) {
	CHECK(OB_VIBE_COUNT == 14);
	CHECK(OB_VIBE_COUNT % 2 == 0); // two pills to a row: the last row is full
	CHECK(strcmp(ob_vibe_name(OB_VIBE_SEMI_FORMAL), "semi-formal") == 0);
	CHECK(strcmp(ob_vibe_title(OB_VIBE_SEMI_FORMAL), "Semi-formal") == 0);
	CHECK(strcmp(ob_vibe_name(OB_VIBE_DATE_NIGHT), "date night") == 0);
	CHECK(strcmp(ob_vibe_title(OB_VIBE_DATE_NIGHT), "Date night") == 0);
	CHECK(strcmp(ob_vibe_name(OB_VIBE_CASUAL), "casual") == 0);
	CHECK(strcmp(ob_vibe_name(OB_VIBE_GYM), "gym") == 0);
	CHECK(ob_vibe_name(-1) == NULL && ob_vibe_name(OB_VIBE_COUNT) == NULL);
	// What's the vibe? lists every preset in this order, casual ones first and dressy last (F51), as the
	// server's picker.VIBES does.
	static const char *const names[] = {"casual", "laid-back", "lounge", "outdoors", "gym", "athletic", "school",
		"night out", "smart casual", "work", "date night", "semi-formal", "church", "formal"};
	static const char *const titles[] = {"Casual", "Laid-back", "Lounge", "Outdoors", "Gym", "Athletic", "School",
		"Night out", "Smart casual", "Work", "Date night", "Semi-formal", "Church", "Formal"};
	CHECK(sizeof names / sizeof names[0] == OB_VIBE_COUNT);
	for (int v = 0; v < OB_VIBE_COUNT; v++) {
		CHECK(strcmp(ob_vibe_name(v), names[v]) == 0);
		CHECK(strcmp(ob_vibe_title(v), titles[v]) == 0);
	}
	CHECK(OB_VIBE_ATHLETIC == OB_VIBE_GYM + 1 && OB_VIBE_FORMAL == OB_VIBE_COUNT - 1);

	char buf[256];
	CHECK(ob_vibe_tidy(buf, sizeof buf, "  job   interview \n") == 13 && strcmp(buf, "job interview") == 0);
	CHECK(ob_vibe_tidy(buf, sizeof buf, "   ") == 0 && buf[0] == 0);
	CHECK(ob_vibe_tidy(buf, sizeof buf, NULL) == 0);
	char longer[260];
	memset(longer, 'a', 201);
	longer[201] = 0;
	CHECK(ob_vibe_tidy(buf, sizeof buf, longer) == -1);
	longer[200] = 0;
	CHECK(ob_vibe_tidy(buf, sizeof buf, longer) == 200);
	CHECK(ob_vibe_tidy(buf, 4, "picnic") == -1);
	// 100 two-byte characters are 100 characters, not 200 bytes too many.
	char wide[260] = "";
	for (int i = 0; i < 101; i++) strcat(wide, "\xC3\xA9");
	CHECK(ob_vibe_tidy(buf, sizeof buf, wide) == 202);
}

static void test_stack_order(void) {
	int order[4];
	CHECK(ob_stack_order(1, 1, order) == 4);
	CHECK(order[0] == OB_JACKET && order[1] == OB_SHIRT && order[2] == OB_PANTS && order[3] == OB_SHOES);
	CHECK(ob_stack_order(1, 0, order) == 3);
	CHECK(order[0] == OB_SHIRT && order[1] == OB_PANTS && order[2] == OB_SHOES);
	CHECK(ob_stack_order(0, 1, order) == 3 && order[0] == OB_SHIRT);
}

static void test_weather_line(void) {
	char buf[128];
	CHECK(ob_weather_line(buf, sizeof buf, 58, 36, 47, 10) > 0);
	CHECK(strcmp(buf, "High 58\xC2\xB0 / low 36\xC2\xB0, feels like 47\xC2\xB0, 10% rain") == 0);
	CHECK(ob_weather_line(buf, sizeof buf, 58.4, 36, OB_NO_VALUE, OB_NO_VALUE) > 0);
	CHECK(strcmp(buf, "High 58\xC2\xB0 / low 36\xC2\xB0") == 0);
	CHECK(ob_weather_line(buf, sizeof buf, OB_NO_VALUE, OB_NO_VALUE, OB_NO_VALUE, 80) > 0);
	CHECK(strcmp(buf, "80% rain") == 0);
	CHECK(ob_weather_line(buf, sizeof buf, OB_NO_VALUE, OB_NO_VALUE, OB_NO_VALUE, OB_NO_VALUE) == 0 && !buf[0]);
	CHECK(ob_weather_line(buf, 8, 58, 36, 47, 10) == -1);
}

static void test_reasons(void) {
	CHECK(OB_REASON_COUNT == 11);
	for (int r = 0; r < OB_REASON_COUNT; r++) {
		CHECK(ob_reason_from_name(ob_reason_name(r)) == r);
		CHECK(ob_reason_title(r) && ob_reason_effect(r));
	}
	CHECK(strcmp(ob_reason_name(OB_REASON_COLORS_CLASH), "colors-clash") == 0);
	CHECK(strcmp(ob_reason_title(OB_REASON_FIT), "Doesn't fit") == 0);
	CHECK(strstr(ob_reason_effect(OB_REASON_TOO_DRESSY), "save or edit") != NULL);
	CHECK(ob_reason_from_name("ugly") == -1 && ob_reason_from_name(NULL) == -1);
}

static void test_doesnt_work(void) {
	int shirt = 1 << OB_SHIRT, jacket = 1 << OB_JACKET;
	CHECK(ob_doesnt_work_problem(shirt, 0, OB_REASON_STAINED, 0) == NULL);
	CHECK(ob_doesnt_work_problem(OB_PIECES_ALL, 0, OB_REASON_TOO_WARM, 0) == NULL);
	CHECK(strstr(ob_doesnt_work_problem(0, 0, OB_REASON_FIT, 0), "pieces") != NULL);
	CHECK(strstr(ob_doesnt_work_problem(jacket, 0, OB_REASON_FIT, 0), "no jacket") != NULL);
	CHECK(ob_doesnt_work_problem(jacket, 1, OB_REASON_FIT, 0) == NULL);
	CHECK(strstr(ob_doesnt_work_problem(shirt, 0, -1, 0), "reason") != NULL);
	CHECK(ob_doesnt_work_problem(shirt, 0, -1, 12) == NULL); // typed text alone is Other
	CHECK(strstr(ob_doesnt_work_problem(shirt, 0, OB_REASON_OTHER, 0), "few words") != NULL);
	CHECK(ob_doesnt_work_problem(shirt, 0, OB_REASON_FIT, 12) == NULL); // a chip may carry text too
	CHECK(strstr(ob_doesnt_work_problem(shirt, 0, OB_REASON_OTHER, 501), "500") != NULL);
	CHECK(ob_doesnt_work_problem(shirt, 0, OB_REASON_OTHER, 500) == NULL);
	CHECK(ob_doesnt_work_reason(-1, 5) == OB_REASON_OTHER);
	CHECK(ob_doesnt_work_reason(-1, 0) == -1);
	CHECK(ob_doesnt_work_reason(OB_REASON_LENT, 5) == OB_REASON_LENT);
}

static void test_tag_change_line(void) {
	char buf[96];
	CHECK(ob_tag_change_line(buf, sizeof buf, "formality", 3, 4) > 0);
	CHECK(strcmp(buf, "Formality 3 to 4 (it is dressier than tagged)") == 0);
	CHECK(ob_tag_change_line(buf, sizeof buf, "warmth", 3, 2) > 0);
	CHECK(strcmp(buf, "Warmth 3 to 2 (it is cooler than tagged)") == 0);
	CHECK(ob_tag_change_line(buf, sizeof buf, "warmth", 3, 3) > 0 && strcmp(buf, "Warmth stays 3") == 0);
	CHECK(ob_tag_change_line(buf, sizeof buf, "color", 3, 4) == -1);
	CHECK(ob_tag_change_line(buf, 10, "formality", 3, 4) == -1);
}

int main(int argc, char **argv) {
	if (argc == 2 && strcmp(argv[1], "reasons") == 0) {
		for (int r = 0; r < OB_REASON_COUNT; r++) printf("%s\n", ob_reason_name(r));
		return 0;
	}
	test_vibes();
	test_stack_order();
	test_weather_line();
	test_reasons();
	test_doesnt_work();
	test_tag_change_line();
	if (failures) {
		fprintf(stderr, "%d of %d checks failed\n", failures, checks);
		return 1;
	}
	printf("ok %d checks\n", checks);
	return 0;
}
