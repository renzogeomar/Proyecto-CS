CREATE TABLE "curso" (
    "course_id" BIGINT NOT NULL,
    "course_name" TEXT NOT NULL,
    "professor_id" BIGINT NOT NULL,
    PRIMARY KEY ("course_id")
);

CREATE TABLE "matricula" (
    "course_id" BIGINT NOT NULL,
    "grade" NUMERIC NOT NULL,
    "student_id" BIGINT NOT NULL,
    PRIMARY KEY ("course_id", "student_id")
);

CREATE TABLE "profesor" (
    "professor_id" BIGINT NOT NULL,
    "professor_name" TEXT NOT NULL,
    PRIMARY KEY ("professor_id")
);

CREATE TABLE "estudiante" (
    "student_id" BIGINT NOT NULL,
    "student_name" TEXT NOT NULL,
    PRIMARY KEY ("student_id")
);

ALTER TABLE "curso" ADD FOREIGN KEY ("professor_id") REFERENCES "profesor" ("professor_id") ON DELETE RESTRICT;

CREATE INDEX ON "curso" ("professor_id");

ALTER TABLE "matricula" ADD FOREIGN KEY ("course_id") REFERENCES "curso" ("course_id") ON DELETE RESTRICT;

ALTER TABLE "matricula" ADD FOREIGN KEY ("student_id") REFERENCES "estudiante" ("student_id") ON DELETE RESTRICT;

CREATE INDEX ON "matricula" ("student_id");
