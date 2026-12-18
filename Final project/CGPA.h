
#ifndef CGPA_H
#define CGPA_H

#include <string>

struct Course {
    std::string name;
    int creditHours;
    double gradePoint;
};

struct Semester {
    int numCourses;
    Course courses[10];
    double gpa;
};

struct Student {
    std::string name;
    int rollNo;
    int numSemesters;
    Semester semesters[10];
};

double calculateGPA(Semester &sem);
double calculateCGPA(Semester semesters[], int numSemesters);
void addStudent();
void displayStudents();
void updateStudent();
void deleteStudent();

#endif
