import { it, expect } from "vitest";
import { compareIngredients } from "./PlateShare.jsx";

it("keeps the same ingredient order across different denominators", () => {
  const a = {name:"Tomato", grams:150, calories:25};
  const b = {name:"Feta", grams:50, calories:100};
  expect(compareIngredients([a,b])).toEqual([
    {...a,massShare:.75,energyShare:.2}, {...b,massShare:.25,energyShare:.8}
  ]);
});
it("omits the comparison if a share would be undefined or misleading", () => {
  const zero = {grams:12, calories:0};
  expect(compareIngredients([zero,zero])).toEqual([]);
  expect(compareIngredients([zero,{grams:1}])).toEqual([]);
  expect(compareIngredients([{grams:5,calories:2}])).toEqual([]);
  expect(compareIngredients([])).toEqual([]);
});
it("uses edited quantities and includes zero-calorie ingredients", () => {
  const second = {grams:25,calories:20};
  const water = {grams:75,calories:0};
  expect(compareIngredients([water,second])[1].energyShare).toBe(1);
  expect(compareIngredients([water,{...second,grams:75}])[1].massShare).toBe(.5);
});
