import java.nio.file.*;
import java.util.*;

/** Reads inventory CSV (id,customer,monthly_usd) and prints monthly cost per customer. */
public class CostByCustomer {
    public static void main(String[] args) throws Exception {
        Map<String, Double> total = new TreeMap<>();
        List<String> lines = Files.readAllLines(Path.of(args[0]));
        for (String line : lines.subList(1, lines.size())) {
            String[] c = line.split(",");
            total.merge(c[1].isBlank() ? "UNLABELLED" : c[1], Double.parseDouble(c[2]), Double::sum);
        }
        total.forEach((k, v) -> System.out.printf("%-12s USD %8.2f  INR %9.0f%n", k, v, v * 92.35));
    }
}
